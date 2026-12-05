package com.pastors.timeline;

import org.springframework.stereotype.Component;

/**
 * 成片导出的 Mock 渲染器（M7 骨架）。
 *
 * <p><b>不调用真实 FFmpeg</b>：{@link #render} 只按固定参数模板返回结果，用于打通
 * 「导出记录落库 → 回填产物」的链路。真实渲染接入时替换本类即可，调用方签名不变。
 */
@Component
public class MockFfmpegRenderer {

    /** Mock 产物引用。 */
    public static final String MOCK_OUTPUT_REF = "mock-output.mp4";

    /** 固定编码参数模板：H.264 视频 + AAC 音频，1080p24，4M 码率。 */
    private static final String PARAMS_TEMPLATE = "{\"format\":\"mp4\",\"vcodec\":\"libx264\","
            + "\"acodec\":\"aac\",\"width\":1920,\"height\":1080,\"fps\":24,\"bitrate\":\"4M\"}";

    /**
     * 渲染结果。
     *
     * @param outputRef    产物引用
     * @param ffmpegParams 编码参数（JSON 文本）
     */
    public record RenderResult(String outputRef, String ffmpegParams) {
    }

    /**
     * Mock 渲染：不读写任何文件、不启动外部进程，直接返回固定产物引用与参数模板。
     *
     * @param export 待渲染的导出记录（本实现不读取其字段，保留入参以便真实实现替换）
     * @return 固定产物引用 {@value #MOCK_OUTPUT_REF} + 固定参数模板
     */
    public RenderResult render(Export export) {
        return new RenderResult(MOCK_OUTPUT_REF, PARAMS_TEMPLATE);
    }
}
