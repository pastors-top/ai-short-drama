package com.pastors.identity;

import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Base64;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;

final class PasswordHash {
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final int ITERATIONS = 600_000;
    static String random() {
        byte[] bytes = new byte[32]; RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }
    static String encode(String password) {
        String salt = random();
        return "pbkdf2-sha256$" + ITERATIONS + "$" + salt + "$" + derive(password, salt, ITERATIONS);
    }
    static boolean matches(String password, String encoded) {
        if (password == null || password.length() > 128) return false;
        String[] parts = encoded.split("\\$");
        return parts.length == 4 && MessageDigest.isEqual(
            derive(password, parts[2], Integer.parseInt(parts[1])).getBytes(java.nio.charset.StandardCharsets.UTF_8),
            parts[3].getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }
    private static String derive(String password, String salt, int iterations) {
        PBEKeySpec spec = new PBEKeySpec(password.toCharArray(), Base64.getUrlDecoder().decode(salt), iterations, 256);
        try { return Base64.getEncoder().encodeToString(SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded()); }
        catch (java.security.GeneralSecurityException e) { throw new IllegalStateException("Password hashing unavailable", e); }
        finally { spec.clearPassword(); }
    }
    static String digest(String value) {
        try { return java.util.HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(java.nio.charset.StandardCharsets.UTF_8))); }
        catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}
