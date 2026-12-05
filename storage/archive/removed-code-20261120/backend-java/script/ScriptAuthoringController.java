package com.pastors.script;

import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Project-scoped manual authoring. IDs and parent relationships never change. */
@RestController
@RequestMapping("/api/v1/projects/{projectId}/script-authoring")
public class ScriptAuthoringController {
    private final JdbcTemplate db;
    public ScriptAuthoringController(JdbcTemplate db) { this.db = db; }

    private record Kind(String table, String parent, String parentTable, String order, String revision,
                        List<String> fields) {}
    private static final Map<String, Kind> KINDS = Map.of(
        "episodes", new Kind("episodes", "script_id", "scripts", "episode_number", "version", List.of("episode_number", "title")),
        "scenes", new Kind("scenes", "episode_id", "episodes", "scene_number", "version", List.of("scene_number", "title", "content")),
        "dialogues", new Kind("dialogues", "scene_id", "scenes", "order_index", "revision", List.of("character_id", "line", "order_index")),
        "shots", new Kind("shots", "scene_id", "scenes", "shot_number", "revision", List.of("shot_number", "shot_type", "camera", "action", "duration_ms")),
        "storyboards", new Kind("storyboards", "shot_id", "shots", "version", "version", List.of("prompt"))
    );
    private static ResponseStatusException error(HttpStatus status, String message) { return new ResponseStatusException(status, message); }
    private Kind kind(String name) { Kind k = KINDS.get(name); if (k == null) throw error(HttpStatus.NOT_FOUND, "Unknown resource"); return k; }
    private void project(UUID id) { if (db.queryForObject("SELECT count(*) FROM projects WHERE id=?", Integer.class, id) == 0) throw error(HttpStatus.NOT_FOUND, "Project not found"); }
    private UUID uuid(Object value, String name) { try { return UUID.fromString(Objects.toString(value, "")); } catch (IllegalArgumentException e) { throw error(HttpStatus.BAD_REQUEST, name + " must be a UUID"); } }
    private int integer(Object value, String name, int min) {
        try { int n = Integer.parseInt(Objects.toString(value, "")); if (n < min) throw new NumberFormatException(); return n; }
        catch (NumberFormatException e) { throw error(HttpStatus.BAD_REQUEST, name + " must be an integer >= " + min); }
    }
    private String text(Object value, String name) { if (!(value instanceof String s) || s.isBlank() || s.length() > 100000) throw error(HttpStatus.BAD_REQUEST, name + " must be nonblank text of at most 100000 characters"); return s; }
    private void exact(Map<String,Object> body, Set<String> allowed) { if (!allowed.containsAll(body.keySet())) throw error(HttpStatus.BAD_REQUEST, "Unknown fields"); }
    private Object field(String f, Object value) {
        return switch (f) {
            case "character_id" -> uuid(value, f);
            case "episode_number", "scene_number", "shot_number", "duration_ms" -> integer(value, f, 1);
            case "order_index" -> integer(value, f, 0);
            default -> text(value, f);
        };
    }
    private String ownerQuery(String table) {
        return switch (table) {
            case "scripts" -> "SELECT s.project_id FROM scripts s WHERE s.id=?";
            case "episodes" -> "SELECT s.project_id FROM episodes e JOIN scripts s ON s.id=e.script_id WHERE e.id=?";
            case "scenes" -> "SELECT s.project_id FROM scenes c JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE c.id=?";
            case "dialogues" -> "SELECT s.project_id FROM dialogues d JOIN scenes c ON c.id=d.scene_id JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE d.id=?";
            case "shots" -> "SELECT s.project_id FROM shots h JOIN scenes c ON c.id=h.scene_id JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE h.id=?";
            case "storyboards" -> "SELECT s.project_id FROM storyboards b JOIN shots h ON h.id=b.shot_id JOIN scenes c ON c.id=h.scene_id JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id WHERE b.id=?";
            default -> throw new IllegalArgumentException();
        };
    }
    private void owns(UUID projectId, String table, UUID id) {
        List<UUID> owners = db.query(ownerQuery(table), (rs, n) -> rs.getObject(1, UUID.class), id);
        if (owners.isEmpty() || !projectId.equals(owners.get(0))) throw error(HttpStatus.NOT_FOUND, "Resource not found in project");
    }
    private Map<String,Object> row(String table, UUID id) { return db.queryForMap("SELECT * FROM " + table + " WHERE id=?", id); }
    private void character(UUID sceneId, UUID characterId) {
        Integer count = db.queryForObject("SELECT count(*) FROM scenes c JOIN episodes e ON e.id=c.episode_id JOIN scripts s ON s.id=e.script_id JOIN characters ch ON ch.novel_id=s.novel_id WHERE c.id=? AND ch.id=?", Integer.class, sceneId, characterId);
        if (count == 0) throw error(HttpStatus.BAD_REQUEST, "Character must belong to the script's novel");
    }

    /** Explicitly associate an unassigned legacy novel; never silently reassign it. */
    @PutMapping("/novels/{novelId}/association") @Transactional
    public Map<String,Object> associate(@PathVariable UUID projectId, @PathVariable UUID novelId) {
        project(projectId);
        int n = db.update("UPDATE novels SET project_id=? WHERE id=? AND project_id IS NULL", projectId, novelId);
        if (n == 0) {
            List<UUID> owners = db.query("SELECT project_id FROM novels WHERE id=?", (rs, i) -> rs.getObject(1, UUID.class), novelId);
            if (owners.isEmpty()) throw error(HttpStatus.NOT_FOUND, "Novel not found");
            if (!projectId.equals(owners.get(0))) throw error(HttpStatus.CONFLICT, "Novel already belongs to another project");
        }
        return Map.of("novelId", novelId, "projectId", projectId);
    }
    @PostMapping("/scripts") @ResponseStatus(HttpStatus.CREATED) @Transactional
    public Map<String,Object> createScript(@PathVariable UUID projectId, @RequestBody Map<String,Object> body) {
        exact(body, Set.of("novel_id", "title")); project(projectId);
        UUID novel = uuid(body.get("novel_id"), "novel_id"); String title = text(body.get("title"), "title");
        if (db.queryForObject("SELECT count(*) FROM novels WHERE id=? AND project_id=?", Integer.class, novel, projectId) == 0) throw error(HttpStatus.NOT_FOUND, "Novel not found in project");
        UUID id=UUID.randomUUID(); db.update("INSERT INTO scripts(id,project_id,novel_id,title,version) VALUES (?,?,?,?,1)", id,projectId,novel,title); return row("scripts", id);
    }
    @GetMapping("/scripts") public List<Map<String,Object>> scripts(@PathVariable UUID projectId) { project(projectId); return db.queryForList("SELECT * FROM scripts WHERE project_id=? ORDER BY created_at,id", projectId); }
    @GetMapping("/scripts/{id}") public Map<String,Object> script(@PathVariable UUID projectId, @PathVariable UUID id) { owns(projectId,"scripts",id); return row("scripts",id); }
    /** Portable nested export, preserving every database ID and revision. */
    @GetMapping("/scripts/{id}/export") @Transactional(readOnly = true)
    public Map<String,Object> export(@PathVariable UUID projectId, @PathVariable UUID id) {
        owns(projectId,"scripts",id);
        Map<String,Object> result=new LinkedHashMap<>(row("scripts",id));
        List<Map<String,Object>> episodes=new ArrayList<>();
        for (Map<String,Object> e:db.queryForList("SELECT * FROM episodes WHERE script_id=? ORDER BY episode_number,id",id)) {
            Map<String,Object> episode=new LinkedHashMap<>(e); List<Map<String,Object>> scenes=new ArrayList<>();
            for (Map<String,Object> c:db.queryForList("SELECT * FROM scenes WHERE episode_id=? ORDER BY scene_number,id",e.get("id"))) {
                Map<String,Object> scene=new LinkedHashMap<>(c);
                scene.put("dialogues",db.queryForList("SELECT * FROM dialogues WHERE scene_id=? ORDER BY order_index,id",c.get("id")));
                List<Map<String,Object>> shots=new ArrayList<>();
                for(Map<String,Object> h:db.queryForList("SELECT * FROM shots WHERE scene_id=? ORDER BY shot_number,id",c.get("id"))) {
                    Map<String,Object> shot=new LinkedHashMap<>(h);
                    shot.put("storyboards",db.queryForList("SELECT * FROM storyboards WHERE shot_id=? ORDER BY version,id",h.get("id"))); shots.add(shot);
                }
                scene.put("shots",shots); scenes.add(scene);
            }
            episode.put("scenes",scenes); episodes.add(episode);
        }
        result.put("episodes",episodes); return result;
    }
    @PutMapping("/scripts/{id}") @Transactional public Map<String,Object> updateScript(@PathVariable UUID projectId, @PathVariable UUID id, @RequestBody Map<String,Object> body) {
        exact(body, Set.of("title","revision")); owns(projectId,"scripts",id); int rev=integer(body.get("revision"),"revision",1); String title=text(body.get("title"),"title");
        if (db.update("UPDATE scripts SET title=?,version=version+1 WHERE id=? AND project_id=? AND version=?",title,id,projectId,rev)==0) throw error(HttpStatus.CONFLICT,"Stale revision"); return row("scripts",id);
    }
    @GetMapping("/{type}/{id}") public Map<String,Object> get(@PathVariable UUID projectId, @PathVariable String type, @PathVariable UUID id) { Kind k=kind(type); owns(projectId,k.table(),id); return row(k.table(),id); }
    @GetMapping("/{type}/by-parent/{parentId}") public List<Map<String,Object>> list(@PathVariable UUID projectId, @PathVariable String type, @PathVariable UUID parentId) {
        Kind k=kind(type); owns(projectId,k.parentTable(),parentId); return db.queryForList("SELECT * FROM "+k.table()+" WHERE "+k.parent()+"=? ORDER BY "+k.order()+",id",parentId);
    }
    @PostMapping("/{type}/by-parent/{parentId}") @ResponseStatus(HttpStatus.CREATED) @Transactional
    public Map<String,Object> create(@PathVariable UUID projectId, @PathVariable String type, @PathVariable UUID parentId, @RequestBody Map<String,Object> body) {
        Kind k=kind(type); exact(body,new HashSet<>(k.fields())); owns(projectId,k.parentTable(),parentId);
        // Lock the parent to serialize number allocation and duplicate checks.
        db.queryForObject("SELECT id FROM "+k.parentTable()+" WHERE id=? FOR UPDATE", UUID.class,parentId);
        List<Object> values=new ArrayList<>(); for(String f:k.fields()) values.add(field(f,body.get(f)));
        if(type.equals("dialogues")) character(parentId,(UUID)values.get(0));
        int version=1;
        if(type.equals("storyboards")) version=db.queryForObject("SELECT COALESCE(max(version),0)+1 FROM storyboards WHERE shot_id=?",Integer.class,parentId);
        else { int index=k.fields().indexOf(k.order()); if(db.queryForObject("SELECT count(*) FROM "+k.table()+" WHERE "+k.parent()+"=? AND "+k.order()+"=?",Integer.class,parentId,values.get(index))>0) throw error(HttpStatus.CONFLICT,"Order number already exists"); }
        UUID id=UUID.randomUUID(); String cols=String.join(",",k.fields()); String placeholders=String.join(",",Collections.nCopies(values.size(),"?"));
        List<Object> args=new ArrayList<>(); args.add(id); args.add(parentId); args.addAll(values);
        String extra=type.equals("storyboards")?",version":""; String extraValue=type.equals("storyboards")?",?":""; if(type.equals("storyboards")) args.add(version);
        db.update("INSERT INTO "+k.table()+"(id,"+k.parent()+","+cols+extra+") VALUES (?, ?,"+placeholders+extraValue+")",args.toArray()); return row(k.table(),id);
    }
    @PutMapping("/{type}/{id}") @Transactional
    public Map<String,Object> update(@PathVariable UUID projectId, @PathVariable String type, @PathVariable UUID id, @RequestBody Map<String,Object> body) {
        Kind k=kind(type); if(type.equals("storyboards")) throw error(HttpStatus.METHOD_NOT_ALLOWED,"Create a new storyboard version instead");
        Set<String> fields=new HashSet<>(k.fields()); fields.add("revision"); exact(body,fields); owns(projectId,k.table(),id);
        Map<String,Object> existing=row(k.table(),id); UUID parent=(UUID)existing.get(k.parent());
        db.queryForObject("SELECT id FROM "+k.parentTable()+" WHERE id=? FOR UPDATE",UUID.class,parent);
        List<Object> values=new ArrayList<>(); for(String f:k.fields()) values.add(field(f,body.get(f)));
        if(type.equals("dialogues")) character(parent,(UUID)values.get(0));
        int index=k.fields().indexOf(k.order()); if(db.queryForObject("SELECT count(*) FROM "+k.table()+" WHERE "+k.parent()+"=? AND "+k.order()+"=? AND id<>?",Integer.class,parent,values.get(index),id)>0) throw error(HttpStatus.CONFLICT,"Order number already exists");
        int rev=integer(body.get("revision"),"revision",1); String assignments=String.join(",",k.fields().stream().map(f->f+"=?").toList()); values.add(id); values.add(rev);
        if(db.update("UPDATE "+k.table()+" SET "+assignments+","+k.revision()+"="+k.revision()+"+1 WHERE id=? AND "+k.revision()+"=?",values.toArray())==0) throw error(HttpStatus.CONFLICT,"Stale revision"); return row(k.table(),id);
    }
}


