package com.pastors.task;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

/** Files exchanged with workers over HTTP; the control plane computes every stored hash itself. */
@Component
public class ArtifactStore {
    private final Path root;

    public ArtifactStore(@Value("${STORAGE_ROOT:../storage}") String root) {
        this.root = Path.of(root).toAbsolutePath().normalize();
    }

    public record Staged(Path path, String sha256, long size, String mediaType) {}

    public Staged stage(UUID task, int attempt, int index, InputStream body, long maxBytes) throws IOException {
        Path dir = root.resolve(".uploads").resolve(task.toString()).resolve(Integer.toString(attempt));
        Files.createDirectories(dir);
        Path part = dir.resolve(index + ".part"), target = dir.resolve(Integer.toString(index));
        MessageDigest digest = sha256();
        byte[] head = new byte[16];
        int headLength = 0;
        long size = 0;
        try (OutputStream out = Files.newOutputStream(part)) {
            byte[] buffer = new byte[1 << 16];
            for (int n; (n = body.read(buffer)) > 0; ) {
                size += n;
                if (size > maxBytes) throw new ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE, "artifact exceeds size limit");
                if (headLength < head.length) {
                    int copy = Math.min(n, head.length - headLength);
                    System.arraycopy(buffer, 0, head, headLength, copy);
                    headLength += copy;
                }
                digest.update(buffer, 0, n);
                out.write(buffer, 0, n);
            }
        } catch (IOException | RuntimeException e) {
            Files.deleteIfExists(part);
            throw e;
        }
        String mediaType = sniff(head, headLength);
        if (size == 0 || mediaType == null) {
            Files.deleteIfExists(part);
            throw new ResponseStatusException(HttpStatus.UNSUPPORTED_MEDIA_TYPE, "artifact must be PNG, MP4 or WAV");
        }
        Files.move(part, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
        return new Staged(target, HexFormat.of().formatHex(digest.digest()), size, mediaType);
    }

    /** Moves a staged upload to its permanent key; keys are server-built, never worker-supplied. */
    public void publish(String stagedPath, String objectKey) throws IOException {
        Path target = resolve(objectKey);
        Files.createDirectories(target.getParent());
        Files.move(Path.of(stagedPath), target, StandardCopyOption.ATOMIC_MOVE);
    }

    /** Writes server-produced bytes under a fresh key; returns the sha256. */
    public String write(String objectKey, byte[] bytes) throws IOException {
        Path target = resolve(objectKey);
        Files.createDirectories(target.getParent());
        Path part = target.resolveSibling(target.getFileName() + ".part");
        Files.write(part, bytes);
        Files.move(part, target, StandardCopyOption.ATOMIC_MOVE);
        return HexFormat.of().formatHex(sha256().digest(bytes));
    }

    public Path resolve(String objectKey) {
        Path path = root.resolve(objectKey).normalize();
        if (!path.startsWith(root) || path.startsWith(root.resolve(".uploads"))) throw new IllegalStateException("object key escapes storage root");
        return path;
    }

    static String sniff(byte[] h, int n) {
        if (n >= 8 && (h[0] & 0xff) == 0x89 && h[1] == 'P' && h[2] == 'N' && h[3] == 'G') return "image/png";
        if (n >= 12 && h[4] == 'f' && h[5] == 't' && h[6] == 'y' && h[7] == 'p') return "video/mp4";
        if (n >= 12 && h[0] == 'R' && h[1] == 'I' && h[2] == 'F' && h[3] == 'F' && h[8] == 'W' && h[9] == 'A' && h[10] == 'V' && h[11] == 'E') return "audio/wav";
        return null;
    }

    private static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (java.security.NoSuchAlgorithmException e) { throw new IllegalStateException(e); }
    }
}
