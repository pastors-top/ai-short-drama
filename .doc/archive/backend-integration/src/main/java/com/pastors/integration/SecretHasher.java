package com.pastors.integration;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;

import org.springframework.stereotype.Component;

/**
 * 派生摘要工具：SHA-256 摘要 + 随机 secret 生成（M8 骨架）。
 *
 * <p>本类只产摘要与随机串，<b>不保存任何明文</b>：
 * <ul>
 *   <li>{@link #sha256Hex} —— 明文 API Key / HMAC secret 落库前统一走此处，库里只留摘要；</li>
 *   <li>{@link #randomSecret}、{@link #randomApiKey} —— 用 {@link SecureRandom} 生成，
 *       返回值只交给调用方一次性返回，不写文件、不入库、不打日志。</li>
 * </ul>
 */
@Component
public class SecretHasher {

    /** 摘要算法：SHA-256。 */
    private static final String DIGEST_ALGORITHM = "SHA-256";

    /** 十六进制字符表（小写）。 */
    private static final char[] HEX = "0123456789abcdef".toCharArray();

    /** API Key 明文前缀（便于调用方识别，不参与安全强度）。 */
    private static final String API_KEY_PREFIX = "psk_";

    /** 随机源。 */
    private final SecureRandom random = new SecureRandom();

    /**
     * 计算 SHA-256 摘要，返回小写十六进制（64 字符）。
     *
     * @param plaintext 明文（API Key 或 HMAC secret）
     * @return 小写十六进制摘要
     */
    public String sha256Hex(String plaintext) {
        if (plaintext == null) {
            throw new IllegalArgumentException("待摘要明文不能为空");
        }
        try {
            MessageDigest digest = MessageDigest.getInstance(DIGEST_ALGORITHM);
            return toHex(digest.digest(plaintext.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("JDK 缺少 " + DIGEST_ALGORITHM + " 实现", ex);
        }
    }

    /**
     * 生成 32 字节随机 secret 的小写十六进制串（64 字符）。
     *
     * <p>返回值即「明文 secret」，由调用方一次性交给用户；落库只走 {@link #sha256Hex}。
     */
    public String randomSecret() {
        byte[] buf = new byte[32];
        random.nextBytes(buf);
        return toHex(buf);
    }

    /**
     * 生成新的 API Key 明文：{@code psk_} + 32 字节随机数的小写十六进制（共 68 字符）。
     *
     * <p>返回值即「明文 key」，由调用方一次性交给用户；落库只走 {@link #sha256Hex}。
     */
    public String randomApiKey() {
        byte[] buf = new byte[32];
        random.nextBytes(buf);
        return API_KEY_PREFIX + toHex(buf);
    }

    private static String toHex(byte[] bytes) {
        StringBuilder sb = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) {
            sb.append(HEX[(b >> 4) & 0x0f]);
            sb.append(HEX[b & 0x0f]);
        }
        return sb.toString();
    }
}
