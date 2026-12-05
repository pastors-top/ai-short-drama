package com.pastors.video;

import java.util.List;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/**
 * 视频生成中心 REST 端点（{@code /api/v1/videos}）。
 *
 * <p>只做参数装配与状态码映射，业务全部在 {@link VideoService}。
 */
@RestController
@RequestMapping("/api/v1/videos")
public class VideoController {

    private final VideoService service;

    public VideoController(VideoService service) {
        this.service = service;
    }

    /** 提交视频生成任务 → 201 + VideoGeneration。 */
    @PostMapping
    public ResponseEntity<VideoGeneration> submit(@RequestBody SubmitBody body) {
        if (body == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请求体不能为空");
        }
        VideoGeneration created = service.submit(body.prompt(), body.durationMs(), body.resolution());
        return ResponseEntity.status(HttpStatus.CREATED).body(created);
    }

    /** 任务列表 → 200 + List&lt;VideoGeneration&gt;。 */
    @GetMapping
    public List<VideoGeneration> listTasks() {
        return service.listTasks();
    }

    /** 任务状态 → 200 + VideoGeneration（找不到 404）。 */
    @GetMapping("/{id}")
    public VideoGeneration getTask(@PathVariable("id") UUID id) {
        return service.getTask(id).orElseThrow(() -> notFound("视频任务不存在: " + id));
    }

    /** 推进任务（Mock） → 200 + 终态 VideoGeneration（找不到 404）。 */
    @PostMapping("/{id}/run")
    public VideoGeneration run(@PathVariable("id") UUID id) {
        try {
            return service.run(id);
        } catch (java.util.NoSuchElementException ex) {
            throw notFound(ex.getMessage());
        } catch (IllegalStateException ex) {
            if (ex.getMessage() != null && ex.getMessage().startsWith("视频任务不存在")) {
                throw notFound(ex.getMessage());
            }
            throw new ResponseStatusException(HttpStatus.CONFLICT, ex.getMessage());
        }
    }

    private static ResponseStatusException notFound(String message) {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, message);
    }

    /** 提交任务请求体。 */
    public record SubmitBody(String prompt, long durationMs, String resolution) {
    }
}
