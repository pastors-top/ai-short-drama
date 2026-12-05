package com.pastors.video;

import java.util.Collections;
import java.util.List;
import java.util.Map;

import org.springframework.stereotype.Component;

import com.pastors.generation.AsyncRequest;
import com.pastors.generation.Capabilities;
import com.pastors.generation.InvokeRequest;
import com.pastors.generation.InvokeResponse;
import com.pastors.generation.ModelApiAdapter;
import com.pastors.generation.ModelInfo;
import com.pastors.generation.SubmitResponse;
import com.pastors.generation.TaskState;
import com.pastors.generation.TaskStatus;

/**
 * 视频模型适配器的 Mock 实现（M5 段占位，不接任何真实 H3 / 云端视频模型、不发网络请求）。
 *
 * <p>只实现 {@link ModelApiAdapter} 的 6 个方法，其中只有 {@link #invoke} 返回固定的视频引用，
 * 其余方法返回空 / 固定值。真实视频适配器由后续段落地。
 */
@Component
public class MockVideoAdapter implements ModelApiAdapter {

    /** 固定返回的视频产物引用（供生成链路联调）。 */
    static final String MOCK_VIDEO_REF = "mock-video-ref";

    private static final String MOCK_MODEL_VERSION = "mock-video-0.1.0";

    private static final String MOCK_MODEL_KEY = "mock-video";

    private static final String MOCK_TASK_ID = "mock-video-task-0";

    @Override
    public Capabilities describeCapabilities() {
        return new Capabilities("VIDEO", 0, Map.of());
    }

    @Override
    public List<ModelInfo> listModels() {
        return Collections.emptyList();
    }

    @Override
    public InvokeResponse invoke(InvokeRequest request) {
        return new InvokeResponse(MOCK_VIDEO_REF, Map.of("model_version", MOCK_MODEL_VERSION));
    }

    @Override
    public SubmitResponse submit(AsyncRequest request) {
        return new SubmitResponse(MOCK_TASK_ID);
    }

    @Override
    public TaskStatus query(String providerTaskId) {
        return new TaskStatus(TaskState.SUCCEEDED, 100, null);
    }

    @Override
    public void cancel(String providerTaskId) {
        // Mock：无远端资源可取消，空实现。
    }

    /** Mock 固定模型键，供 Service 组 invoke 入参并落库。 */
    public String modelKey() {
        return MOCK_MODEL_KEY;
    }
}
