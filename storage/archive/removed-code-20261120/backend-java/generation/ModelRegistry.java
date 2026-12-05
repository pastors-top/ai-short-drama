package com.pastors.generation;

import java.util.List;
import java.util.Optional;

/**
 * 模型登记表契约（M1 冻结，3 方法）。
 *
 * <p>实现类由后续段落地，本契约段只冻结签名，不含任何实现。
 */
public interface ModelRegistry {

    /** 登记（或幂等覆盖）一个模型条目，返回落库后的条目。 */
    ModelInfo register(ModelInfo model);

    /** 按对象存储键查询。 */
    Optional<ModelInfo> query(String objectKey);

    /** 列出当前可用模型。 */
    List<ModelInfo> listAvailable();
}
