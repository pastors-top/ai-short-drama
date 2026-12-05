package com.pastors.generation;

import java.util.List;

/**
 * 模型提供方适配器契约（M1 冻结，6 方法）。
 *
 * <p>职责示意见 {@code docs/contracts/provider-adapter.md}。实现类由后续段落地，
 * 本契约段只冻结签名，不含任何实现。
 */
public interface ModelApiAdapter {

    /** 提供方能力声明。 */
    Capabilities describeCapabilities();

    /** 提供方可服务的模型清单。 */
    List<ModelInfo> listModels();

    /** 同步调用。 */
    InvokeResponse invoke(InvokeRequest request);

    /** 提交异步任务。 */
    SubmitResponse submit(AsyncRequest request);

    /** 按提供方任务 ID 查询状态。 */
    TaskStatus query(String providerTaskId);

    /** 按提供方任务 ID 请求取消。 */
    void cancel(String providerTaskId);
}
