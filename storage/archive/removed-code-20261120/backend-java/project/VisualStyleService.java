package com.pastors.project;

import com.fasterxml.jackson.databind.*;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

@Service
public class VisualStyleService {
  private final JdbcTemplate db;
  private final ObjectMapper json;

  public VisualStyleService(JdbcTemplate db, ObjectMapper json) {
    this.db = db;
    this.json = json;
  }

  private static final Map<String, String> LABELS =
      Map.of(
          "chinese_ancient_donghua",
          "国漫古风",
          "cinematic_realism",
          "写实古装电影风",
          "chinese_3d",
          "国风三维CG",
          "chinese_2d",
          "国风二维");

  private ResponseStatusException invalid() {
    return new ResponseStatusException(HttpStatus.BAD_REQUEST, "无效的视觉风格");
  }

  public ObjectNode normalize(JsonNode body, boolean update) {
    if (body == null || !body.isObject() || !body.path("styleId").isTextual()) throw invalid();
    Set<String> allowed =
        update
            ? Set.of("styleId", "customStyle", "expectedVersion", "refresh")
            : Set.of("styleId", "customStyle");
    body.fieldNames()
        .forEachRemaining(
            f -> {
              if (!allowed.contains(f)) throw invalid();
            });
    if (update
        && ((body.has("expectedVersion")
                && (!body.path("expectedVersion").isIntegralNumber()
                    || !body.path("expectedVersion").canConvertToLong()))
            || (body.has("refresh")
                && (!body.path("refresh").isBoolean() || !body.has("expectedVersion")))))
      throw invalid();
    String style = body.path("styleId").asText();
    ObjectNode out = json.createObjectNode().put("styleId", style);
    if (style.equals("custom")) {
      JsonNode c = body.path("customStyle");
      if (!c.isObject()
          || c.size() != 4
          || !c.path("name").isTextual()
          || !c.path("baseStyleId").isTextual()
          || !LABELS.containsKey(c.path("baseStyleId").asText())
          || !c.path("prompt").isTextual()
          || !c.path("negativePrompt").isTextual()) throw invalid();
      String name = c.path("name").asText().trim(),
          prompt = c.path("prompt").asText().trim(),
          negative = c.path("negativePrompt").asText();
      if (name.isEmpty()
          || name.length() > 80
          || prompt.isEmpty()
          || prompt.length() > 2000
          || negative.length() > 1000) throw invalid();
      out.putObject("customStyle")
          .put("name", name)
          .put("baseStyleId", c.path("baseStyleId").asText())
          .put("prompt", prompt)
          .put("negativePrompt", negative);
    } else if (!LABELS.containsKey(style) || body.has("customStyle")) throw invalid();
    return out;
  }

  private Map<String, Object> project(UUID id, boolean lock) {
    var rows =
        db.queryForList(
            "SELECT visual_style_id,visual_style_version,visual_style_custom::text AS"
                + " visual_style_custom FROM projects WHERE id=?"
                + (lock ? " FOR UPDATE" : ""),
            id);
    if (rows.isEmpty()) throw new ResponseStatusException(HttpStatus.NOT_FOUND, "项目不存在");
    return rows.get(0);
  }

  private JsonNode custom(Map<String, Object> row) {
    try {
      return row.get("visual_style_custom") == null
          ? null
          : json.readTree(row.get("visual_style_custom").toString());
    } catch (Exception e) {
      throw new IllegalStateException(e);
    }
  }

  private String model(String style) {
    var rows =
        db.queryForList(
            "SELECT DISTINCT v->>'imageModel' FROM worker_nodes w CROSS JOIN LATERAL"
                + " jsonb_array_elements(w.visual_styles) v WHERE w.last_seen_at>now()-interval '90"
                + " seconds' AND w.capabilities @> '[\"CONCEPT_IMAGE\"]'::jsonb AND v->>'styleId'=?"
                + " AND COALESCE(v->>'imageModel','')<>'' ORDER BY 1",
            String.class,
            style);
    return rows.isEmpty() ? null : rows.get(0);
  }

  public Map<String, Object> get(UUID id) {
    var row = project(id, false);
    JsonNode custom = custom(row);
    var styles = new ArrayList<Map<String, Object>>();
    for (String style :
        List.of(
            "chinese_ancient_donghua", "cinematic_realism", "chinese_3d", "chinese_2d", "custom")) {
      String base =
          style.equals("custom")
              ? (custom == null ? null : custom.path("baseStyleId").asText())
              : style;
      String m = base == null ? null : model(base);
      Map<String, Object> item = new LinkedHashMap<>();
      item.put("styleId", style);
      item.put("label", style.equals("custom") ? "自定义风格" : LABELS.get(style));
      item.put("ready", m != null);
      item.put("reason", m == null ? "没有在线工作节点声明可用于预览的本地图像模型" : "风格效果待确认");
      item.put("qualityStatus", "UNVERIFIED");
      item.put("imageModel", m);
      styles.add(item);
    }
    Map<String, Object> out = new LinkedHashMap<>();
    out.put("styleId", row.get("visual_style_id"));
    out.put("version", row.get("visual_style_version"));
    out.put("customStyle", custom);
    out.put("styles", styles);
    return out;
  }

  @Transactional
  public Map<String, Object> set(UUID id, JsonNode body) {
    ObjectNode n = normalize(body, true);
    var row = project(id, true);
    String style = n.path("styleId").asText();
    JsonNode next = n.get("customStyle");
    if ((style.equals("custom") || "custom".equals(row.get("visual_style_id")))
        && !body.has("expectedVersion")) throw invalid();
    if (body.has("expectedVersion")
        && body.path("expectedVersion").asLong()
            != ((Number) row.get("visual_style_version")).longValue())
      throw new ResponseStatusException(HttpStatus.CONFLICT, "视觉风格已被修改，请刷新后重试");
    if (!style.equals(row.get("visual_style_id"))
        || !Objects.equals(next, custom(row))
        || body.path("refresh").asBoolean(false))
      db.update(
          "UPDATE projects SET visual_style_id=?,visual_style_custom=CAST(? AS"
              + " jsonb),visual_style_version=visual_style_version+1 WHERE id=?",
          style,
          next == null ? null : next.toString(),
          id);
    return get(id);
  }

  public ObjectNode snapshot(UUID id, boolean imageRequired) {
    var row = project(id, true);
    String style = (String) row.get("visual_style_id");
    JsonNode custom = custom(row);
    String m = model(style.equals("custom") ? custom.path("baseStyleId").asText() : style);
    if (imageRequired && m == null)
      throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "所选视觉风格没有在线兼容图像模型，请配置后重试");
    ObjectNode out =
        json.createObjectNode()
            .put("styleId", style)
            .put("version", ((Number) row.get("visual_style_version")).longValue())
            .put("qualityStatus", "UNVERIFIED");
    if (custom == null) out.putNull("customStyle");
    else out.set("customStyle", custom);
    if (m == null) out.putNull("imageModel");
    else out.put("imageModel", m);
    return out;
  }
}
