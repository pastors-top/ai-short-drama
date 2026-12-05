package com.pastors.canvas;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

/**
 * Read-only access to externally written scripts under .doc/小说/&lt;剧名&gt;/.
 * Prompts are returned verbatim; an entry that only describes an edit of another entry is
 * reported as NEEDS_PROMPT instead of being spliced together here.
 */
@Service
public class ScriptLibrary {
    private static final Pattern ENTRY = Pattern.compile("^###\\s+(\\d+\\.\\d+)\\s*(.*)$");
    private static final Pattern CAST_REF = Pattern.compile("`(cast/[^`]+\\.md)`\\s*「([^「」·]+?)\\s*·\\s*([^「」]+?)」");
    private static final Pattern RATIO = Pattern.compile("画幅\\s*(\\d+:\\d+)");
    private static final Pattern SECTION = Pattern.compile("(\\d+\\.\\d+)");
    private static final Pattern SECONDS = Pattern.compile("(\\d+(?:\\.\\d+)?)\\s*[\"″”秒]");
    private final Path root;

    public ScriptLibrary(@Value("${SCRIPTS_ROOT:../.doc/小说}") String root) {
        this.root = Path.of(root).toAbsolutePath().normalize();
    }

    private static ResponseStatusException notFound(String message) { return new ResponseStatusException(HttpStatus.NOT_FOUND, message); }

    Path resolve(String relative) {
        if (relative == null || relative.isBlank() || relative.contains("\\") || relative.startsWith("/")) throw notFound("file not found");
        Path path = root.resolve(relative).normalize();
        if (!path.startsWith(root) || !path.toString().endsWith(".md") || !Files.isRegularFile(path)) throw notFound("file not found");
        for (Path part : root.relativize(path)) if (part.toString().startsWith("_")) throw notFound("file not found");
        return path;
    }

    private static List<String> lines(Path path) {
        try {
            String text = Files.readString(path, StandardCharsets.UTF_8);
            if (text.startsWith("\uFEFF")) text = text.substring(1);
            return List.of(text.replace("\r\n", "\n").split("\n", -1));
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "cannot read " + path.getFileName());
        }
    }

    static String sha256(String text) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) { throw new IllegalStateException(e); }
    }

    public List<Map<String, Object>> dramas() {
        List<Map<String, Object>> result = new ArrayList<>();
        try (Stream<Path> dirs = Files.list(root)) {
            for (Path drama : dirs.filter(Files::isDirectory).filter(p -> !p.getFileName().toString().startsWith("_")).sorted().toList()) {
                Path scripts = drama.resolve("剧本");
                List<Map<String, Object>> files = new ArrayList<>();
                if (Files.isDirectory(scripts)) try (Stream<Path> list = Files.list(scripts)) {
                    for (Path file : list.filter(p -> p.toString().endsWith(".md")).sorted().toList()) {
                        String name = file.getFileName().toString();
                        String kind = name.endsWith("图片提示词.md") ? "PROMPTS" : name.endsWith("剧本.md") ? "SCRIPT" : "OTHER";
                        files.add(Map.of("path", root.relativize(file).toString().replace('\\', '/'), "name", name, "kind", kind));
                    }
                }
                result.add(Map.of("name", drama.getFileName().toString(), "files", files));
            }
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "script library unavailable");
        }
        return result;
    }

    /** Body of a markdown section: the single fenced block if present, otherwise the paragraph text. */
    private static String body(List<String> lines, int from, int to) {
        List<String> blocks = blocks(lines, from, to);
        if (!blocks.isEmpty()) return blocks.get(0);
        StringBuilder text = new StringBuilder();
        for (int i = from; i < to; i++) {
            String line = lines.get(i).strip();
            if (line.isEmpty() || line.startsWith(">")) continue;
            if (text.length() > 0) text.append('\n');
            text.append(line);
        }
        return text.toString();
    }

    private static List<String> blocks(List<String> lines, int from, int to) {
        List<String> blocks = new ArrayList<>();
        StringBuilder current = null;
        for (int i = from; i < to; i++) {
            String line = lines.get(i);
            if (line.strip().startsWith("```")) {
                if (current == null) current = new StringBuilder();
                else { blocks.add(current.toString().strip()); current = null; }
            } else if (current != null) {
                if (current.length() > 0) current.append('\n');
                current.append(line);
            }
        }
        return blocks;
    }

    private static int end(List<String> lines, int start, int level) {
        for (int i = start + 1; i < lines.size(); i++) {
            String line = lines.get(i);
            int hashes = 0;
            while (hashes < line.length() && line.charAt(hashes) == '#') hashes++;
            if (hashes > 0 && hashes <= level && line.length() > hashes && line.charAt(hashes) == ' ') return i;
        }
        return lines.size();
    }

    private String castSection(Path from, String file, String h2, String h3) {
        Path cast = from.getParent().getParent().resolve(file).normalize();
        if (!cast.startsWith(root) || !Files.isRegularFile(cast)) return null;
        List<String> lines = lines(cast);
        for (int i = 0; i < lines.size(); i++) {
            if (!lines.get(i).strip().equals("## " + h2.strip())) continue;
            int sectionEnd = end(lines, i, 2);
            for (int j = i + 1; j < sectionEnd; j++)
                if (lines.get(j).strip().equals("### " + h3.strip())) return body(lines, j + 1, end(lines, j, 3));
        }
        return null;
    }

    public Map<String, Object> prompts(String relative) {
        Path path = resolve(relative);
        List<String> lines = lines(path);
        List<Map<String, Object>> entries = new ArrayList<>();
        String group = "", lastReadyInGroup = null;
        for (int i = 0; i < lines.size(); i++) {
            String line = lines.get(i);
            if (line.startsWith("## ")) { group = line.substring(3).strip(); lastReadyInGroup = null; continue; }
            Matcher m = ENTRY.matcher(line);
            if (!m.matches() || m.group(1).startsWith("0.")) continue;
            int to = end(lines, i, 3);
            String section = m.group(1), title = m.group(2).strip();
            String text = String.join("\n", lines.subList(i + 1, to));
            List<String> blocks = blocks(lines, i + 1, to);
            Map<String, Object> entry = new LinkedHashMap<>();
            entry.put("section", section);
            entry.put("title", title);
            entry.put("group", group);
            Matcher used = Pattern.compile("用于：(.+)").matcher(text);
            entry.put("usedFor", used.find() ? used.group(1).strip() : "");
            String prompt = null, note = null, base = null;
            Matcher castRef = CAST_REF.matcher(text);
            if (text.contains("逐字复制") && castRef.find()) {
                prompt = castSection(path, castRef.group(1), castRef.group(2), castRef.group(3));
                note = prompt == null ? "引用的 " + castRef.group(1) + "「" + castRef.group(2) + " · " + castRef.group(3) + "」未找到" : "逐字取自 " + castRef.group(1) + "「" + castRef.group(2) + " · " + castRef.group(3) + "」";
            } else if (text.contains("构图句换成")) {
                Matcher baseRef = Pattern.compile("在\\s*(\\d+\\.\\d+)\\s*基础上").matcher(text);
                base = baseRef.find() ? baseRef.group(1) : lastReadyInGroup;
                note = "只给了替换构图句，需要在提示词文件里补全单段版后再出图";
                entry.put("replacement", blocks.isEmpty() ? null : blocks.get(0));
            } else if (blocks.size() == 1) {
                prompt = blocks.get(0);
            } else {
                note = blocks.isEmpty() ? "没有找到提示词代码块" : "有多段代码块，无法判断用哪一段";
            }
            entry.put("status", prompt == null ? "NEEDS_PROMPT" : "READY");
            entry.put("prompt", prompt);
            entry.put("note", note);
            entry.put("base", base);
            String ratio = null;
            if (prompt != null) {
                Matcher r = RATIO.matcher(prompt);
                while (r.find()) ratio = r.group(1);
            }
            entry.put("ratio", ratio != null ? ratio : group.contains("场景") || group.contains("双人") ? "9:16" : "3:4");
            entry.put("source", prompt == null ? null : Map.of("file", relative, "section", section, "sha256", sha256(prompt)));
            if (prompt != null) lastReadyInGroup = section;
            entries.add(entry);
        }
        Map<String, Object> result = new LinkedHashMap<>();
        result.put("file", relative);
        result.put("entries", entries);
        result.put("keyframes", keyframes(lines));
        return result;
    }

    private static List<String> cells(String row) {
        String trimmed = row.strip();
        if (!trimmed.startsWith("|")) return List.of();
        List<String> cells = new ArrayList<>();
        for (String cell : trimmed.substring(1, trimmed.endsWith("|") ? trimmed.length() - 1 : trimmed.length()).split("\\|", -1)) cells.add(cell.strip());
        return cells;
    }

    private static List<Map<String, Object>> keyframes(List<String> lines) {
        List<Map<String, Object>> result = new ArrayList<>();
        List<String> header = null;
        for (String line : lines) {
            List<String> cells = cells(line);
            if (cells.isEmpty()) { header = null; continue; }
            if (cells.contains("参考图") && cells.contains("镜")) { header = cells; continue; }
            if (header == null || cells.get(0).startsWith("-") || cells.size() != header.size()) continue;
            String refs = cells.get(header.indexOf("参考图"));
            List<String> sections = new ArrayList<>();
            Matcher m = SECTION.matcher(refs);
            while (m.find()) sections.add(m.group(1));
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("shot", cells.get(header.indexOf("镜")));
            row.put("references", sections);
            row.put("referenceText", refs);
            int composition = header.indexOf("该镜构图补充");
            row.put("composition", composition >= 0 ? cells.get(composition) : "");
            result.add(row);
        }
        return result;
    }

    public Map<String, Object> shots(String relative) {
        Path path = resolve(relative);
        List<String> lines = lines(path);
        List<Map<String, Object>> shots = new ArrayList<>();
        List<String> header = null;
        String segment = "";
        List<String> requirements = new ArrayList<>();
        for (String line : lines) {
            if (line.startsWith("### ")) segment = line.substring(4).strip();
            if (requirements.isEmpty() && line.startsWith("> 通用要求")) {
                // The note about the 首帧 column is bookkeeping, not a picture requirement.
                for (String sentence : line.replaceFirst("^> 通用要求[:：]\\s*", "").split("(?<=。)"))
                    if (!sentence.isBlank() && !sentence.contains("首帧")) requirements.add(sentence.strip());
            }
            List<String> cells = cells(line);
            if (cells.isEmpty()) { header = null; continue; }
            if (cells.contains("镜") && cells.contains("画面")) { header = cells; continue; }
            if (header == null || cells.get(0).startsWith("-") || cells.size() != header.size()) continue;
            Map<String, Object> shot = new LinkedHashMap<>();
            shot.put("shot", cells.get(header.indexOf("镜")));
            shot.put("segment", segment);
            String duration = header.contains("时长") ? cells.get(header.indexOf("时长")) : "";
            Matcher seconds = SECONDS.matcher(duration);
            shot.put("seconds", seconds.find() ? Double.parseDouble(seconds.group(1)) : null);
            shot.put("camera", header.contains("景别/机位") ? cells.get(header.indexOf("景别/机位")) : "");
            shot.put("picture", cells.get(header.indexOf("画面")));
            int sound = header.indexOf("台词 / 声音") >= 0 ? header.indexOf("台词 / 声音") : header.indexOf("台词/声音");
            shot.put("sound", sound >= 0 ? cells.get(sound) : "");
            shot.put("firstFrame", header.contains("首帧") ? cells.get(header.indexOf("首帧")) : "");
            shots.add(shot);
        }
        return Map.of("file", relative, "shots", shots, "requirements", String.join("", requirements));
    }

    public List<Map<String, Object>> voices(String drama) {
        if (drama == null || drama.isBlank() || drama.startsWith("_") || drama.contains("/") || drama.contains("\\") || drama.contains(".."))
            throw notFound("drama not found");
        Path cast = root.resolve(drama).resolve("cast").normalize();
        if (!cast.startsWith(root) || !Files.isDirectory(cast)) return List.of();
        List<Map<String, Object>> result = new ArrayList<>();
        try (Stream<Path> files = Files.list(cast)) {
            for (Path file : files.filter(p -> p.toString().endsWith(".md")).sorted().toList()) {
                List<String> lines = lines(file);
                for (int i = 0; i < lines.size(); i++) {
                    if (!lines.get(i).strip().equals("## 音色")) continue;
                    List<String> blocks = blocks(lines, i + 1, end(lines, i, 2));
                    if (blocks.isEmpty()) break;
                    String name = file.getFileName().toString().replaceFirst("\\.md$", "");
                    result.add(Map.of("character", name, "style", blocks.get(0), "file", drama + "/cast/" + file.getFileName(),
                                      "sha256", sha256(blocks.get(0))));
                    break;
                }
            }
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.INTERNAL_SERVER_ERROR, "cast unavailable");
        }
        return result;
    }
}
