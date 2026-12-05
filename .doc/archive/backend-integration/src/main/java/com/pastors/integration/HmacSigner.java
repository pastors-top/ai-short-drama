package com.pastors.integration;

import java.nio.charset.StandardCharsets;
import java.security.InvalidKeyException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

import org.springframework.stereotype.Component;

/**
 * Webhook 报文 HMAC 签名与验签（M8 骨架）。
 *
 * <p>算法：JDK 自带 {@link Mac} 的 {@value #ALGORITHM}（HMAC-SHA256），
 * 对 {@code payload} 的 UTF-8 字节以 {@code secret} 为密钥计算，
 * 输出小写十六进制串。验签用 {@link MessageDigest#isEqual} 做恒时比较，
 * 避免逐字符短路带来的时序侧信道。
 */
@Component
public class HmacSigner {

    /** MAC 算法名。 */
    public static final String ALGORITHM = "HmacSHA256";

    /** 十六进制字符表（小写）。 */
    private static final char[] HEX = "0123456789abcdef".toCharArray();

    /**
     * 计算 HMAC-SHA256 签名。
     *
     * @param payload 报文（JSON 文本）
     * @param secret  HMAC 密钥（明文，仅内存内使用，不落盘）
     * @return 小写十六进制签名（64 字符）
     */
    public String sign(String payload, String secret) {
        if (payload == null) {
            throw new IllegalArgumentException("签名报文不能为空");
        }
        if (secret == null || secret.isEmpty()) {
            throw new IllegalArgumentException("签名密钥不能为空");
        }
        try {
            Mac mac = Mac.getInstance(ALGORITHM);
            mac.init(new SecretKeySpec(secret.getBytes(StandardCharsets.UTF_8), ALGORITHM));
            return toHex(mac.doFinal(payload.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException ex) {
            throw new IllegalStateException("JDK 缺少 " + ALGORITHM + " 实现", ex);
        } catch (InvalidKeyException ex) {
            throw new IllegalArgumentException("签名密钥不可用于 " + ALGORITHM, ex);
        }
    }

    /**
     * 恒时验签：先重算签名，再用 {@link MessageDigest#isEqual} 比较（不逐字符短路）。
     *
     * @param payload   报文（JSON 文本）
     * @param secret    HMAC 密钥
     * @param signature 待校验签名（小写十六进制）
     * @return 一致返回 {@code true}；签名缺失或长度不符返回 {@code false}
     */
    public boolean verify(String payload, String secret, String signature) {
        if (signature == null || signature.isEmpty()) {
            return false;
        }
        String expected = sign(payload, secret);
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                signature.toLowerCase().getBytes(StandardCharsets.UTF_8));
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
