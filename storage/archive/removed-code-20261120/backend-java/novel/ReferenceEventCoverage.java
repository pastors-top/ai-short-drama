package com.pastors.novel;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.*;

/** Validates coverage provenance and completeness, not the model's semantic judgment. */
final class ReferenceEventCoverage {
    private ReferenceEventCoverage() {}
    private static void require(boolean condition, String message) {
        if (!condition) throw new IllegalArgumentException(message);
    }
    static boolean required(JsonNode snapshot) {
        String type = snapshot.path("type").asText();
        return ("REFERENCE_SUMMARY".equals(type) && !"CREATION_CORE".equals(snapshot.path("analysisPurpose").asText())) || ("ORIGINAL".equals(snapshot.path("mode").asText())
            && Set.of("REFERENCE_SCRIPT", "REFERENCE_NOVEL_POLISH").contains(type));
    }
    private static int integer(JsonNode n) {
        require(n.isIntegralNumber() && n.canConvertToInt(), "Invalid event coverage offset");
        return n.asInt();
    }
    private static String slice(String text, int from, int to) {
        require(from >= 0 && to >= from && to <= text.codePointCount(0, text.length()), "Event anchor outside source");
        return text.substring(text.offsetByCodePoints(0, from), text.offsetByCodePoints(0, to));
    }
    static void validate(JsonNode snapshot, JsonNode content, JsonNode quality) {
        if (!required(snapshot)) return;
        require(snapshot.path("eventCoverageVersion").isIntegralNumber() && snapshot.path("eventCoverageVersion").asInt() == 1, "Legacy task requires event coverage v1; recreate task");
        JsonNode coverage = quality.path("eventCoverage");
        require(coverage.path("version").isIntegralNumber() && coverage.path("version").asInt() == 1 && "PASSED".equals(coverage.path("status").asText())
            && "selected-source-windows".equals(coverage.path("scope").asText()), "Missing source event coverage");
        require(coverage.path("contentSha256").isTextual() && coverage.path("contentSha256").equals(quality.path("contentSha256")), "Event coverage content digest mismatch");
        List<JsonNode> sources = new ArrayList<>();
        boolean summary = "REFERENCE_SUMMARY".equals(snapshot.path("type").asText());
        if (summary) sources.add(snapshot.path("segment").has("context") ? snapshot.path("segment").path("context") : snapshot.path("segment"));
        else if (snapshot.has("retrievalContext")) snapshot.path("retrievalContext").path("sources").forEach(sources::add);
        else snapshot.path("qualitySources").forEach(sources::add);
        if (!summary && snapshot.has("retrievalContext")) {
            require(snapshot.path("retrievalContext").path("provenance").path("omittedCodePoints").asLong() == 0, "Event coverage requires complete selected source");
            if (snapshot.has("qualitySources")) {
                JsonNode selected=snapshot.path("qualitySources");
                require(selected.isArray() && selected.size()==sources.size(), "Event coverage lost selected ranges");
                for(int i=0;i<sources.size();i++) for(String field:List.of("sourceId","start","text"))
                    require(selected.get(i).path(field).equals(sources.get(i).path(field)), "Event coverage retrieval differs from selected source");
            }
        }
        JsonNode windows = coverage.path("windows");
        require(!sources.isEmpty() && windows.isArray() && !windows.isEmpty() && windows.size() <= 8, "Invalid event coverage windows");
        int index = 0; Set<String> eventIds = new LinkedHashSet<>();
        for (JsonNode source : sources) {
            String text = source.path("text").asText(), sourceId = summary ? snapshot.path("referenceId").asText() : source.path("sourceId").asText();
            int origin = integer(source.path("start")), sourceEnd = origin + text.codePointCount(0,text.length());
            int cursor = summary ? integer(snapshot.path("segment").path("start")) : origin;
            int end = summary ? integer(snapshot.path("segment").path("end")) : sourceEnd;
            require(cursor >= origin && end <= sourceEnd, "Event coverage target outside source");
            if (summary) require(slice(text,cursor-origin,end-origin).equals(snapshot.path("segment").path("text").asText()), "Summary context differs from target");
            while (cursor < end) {
                require(index < windows.size(), "Event coverage omitted source tail");
                JsonNode window = windows.get(index); String windowId = "w"+index++;
                int start = integer(window.path("start")), stop = integer(window.path("end"));
                int left = integer(window.path("contextStart")), right = integer(window.path("contextEnd"));
                require(windowId.equals(window.path("id").asText()) && sourceId.equals(window.path("sourceId").asText())
                    && start == cursor && stop > start && stop <= end && stop-start <= 1000, "Event coverage has gaps or overlapping targets");
                require(left == Math.max(origin,start-600) && right == Math.min(sourceEnd,stop+600), "Event coverage lost neighbouring context");
                JsonNode events = window.path("events");
                boolean blankTarget=slice(text,start-origin,stop-origin).isBlank();
                require(events.isArray() && events.size() <= 7 && (blankTarget ? events.isEmpty() : events.size()>=2), "Missing window events");
                if(!blankTarget) {
                    JsonNode ending=events.get(events.size()-1), anchors=ending.path("anchors");
                    require("window-ending".equals(ending.path("origin").asText()) && anchors.isArray() && anchors.size()==1,
                        "Missing deterministic ending check");
                    require(integer(anchors.get(0).path("start"))==Math.max(start,stop-250) && integer(anchors.get(0).path("end"))==stop,
                        "Ending check omitted source tail");
                    String quote=anchors.get(0).path("quote").asText();int points=quote.codePointCount(0,quote.length());
                    require(("原文结尾："+slice(quote,Math.max(0,points-160),points)).equals(ending.path("obligation").asText()),
                        "Ending check must quote the source instead of inventing an event");
                }
                int eventIndex = 0;
                for (JsonNode event : events) {
                    String id = windowId+"e"+eventIndex++, obligation = event.path("obligation").asText();
                    require(id.equals(event.path("id").asText()) && eventIds.add(id) && !obligation.isBlank()
                        && obligation.codePointCount(0,obligation.length()) <= 180, "Invalid event checklist identity");
                    require(!Set.of("必须保留的事件关系","必须保留的事件","关键事件","未知","不明确").contains(obligation.strip()), "Event checklist contains a placeholder");
                    JsonNode anchors = event.path("anchors");
                    require(anchors.isArray() && !anchors.isEmpty() && anchors.size() <= 4, "Missing event anchors");
                    boolean intersects = false; Set<String> seen = new HashSet<>();
                    for (JsonNode anchor : anchors) {
                        int a = integer(anchor.path("start")), b = integer(anchor.path("end"));
                        require(sourceId.equals(anchor.path("sourceId").asText()) && a >= start && b <= stop && b > a
                            && seen.add(a+":"+b) && slice(text,a-origin,b-origin).equals(anchor.path("quote").asText()), "Event anchor differs from immutable source");
                        if (a < stop && b > start) intersects = true;
                    }
                    require(intersects, "Event only cites neighbouring text");
                }
                cursor = stop;
            }
        }
        require(index == windows.size(), "Unexpected event coverage windows");
        JsonNode checks = coverage.path("checks"); Set<String> covered = new HashSet<>();
        Set<String> paths = ReferenceQuality.units(content).keySet();
        require(checks.isArray() && checks.size() == eventIds.size(), "Event coverage omitted checks");
        for (JsonNode check : checks) {
            String id = check.path("eventId").asText();
            require(eventIds.contains(id) && covered.add(id) && "COVERED".equals(check.path("status").asText()), "Unresolved or duplicate event check");
            JsonNode citations = check.path("paths"); Set<String> seen = new HashSet<>();
            require(citations.isArray() && !citations.isEmpty() && citations.size() <= 12, "Covered event needs candidate citations");
            for (JsonNode path : citations) require(path.isTextual() && paths.contains(path.asText()) && seen.add(path.asText()), "Unknown event candidate citation");
        }
    }
}
