package com.pastors.novel;

import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * 章节（表 {@code novel_chapters}）。每行是一个不可变版本：
 * 修改章节一律插入新行，{@code version} 递增，旧行保留可读。
 *
 * @param id        版本行主键
 * @param novelId   所属小说
 * @param title     标题
 * @param content   正文
 * @param version   版本号，从 1 开始递增
 * @param createdAt 该版本创建时间
 */
public record NovelChapter(
        UUID id,
        UUID chapterId,
        UUID novelId,
        String title,
        String content,
        int version,
        OffsetDateTime createdAt) {
}
