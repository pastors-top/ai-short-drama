package com.pastors.integration;

import java.net.URI;
import java.net.InetAddress;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Base64;
import java.util.List;
import java.util.UUID;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;

@Component
public class WebhookTransport {
    private final JdbcTemplate db;
    private final HmacSigner signer;
    private final String master;
    private final List<String> allowed;
    private final boolean loopback;
    private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).followRedirects(HttpClient.Redirect.NEVER).build();
    public WebhookTransport(JdbcTemplate db, HmacSigner signer,
            @Value("${WEBHOOK_MASTER_KEY:}") String master,
            @Value("${WEBHOOK_ALLOWED_URLS:}") String urls,
            @Value("${WEBHOOK_ALLOW_LOOPBACK:false}") boolean loopback) {
        this.db=db; this.signer=signer; this.master=master;
        this.allowed=List.of(urls.split(",")); this.loopback=loopback;
    }
    private byte[] key() {
        try { byte[] k=Base64.getDecoder().decode(master); if(k.length==32) return k; }
        catch (IllegalArgumentException ignored) { }
        throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Webhook encryption key unavailable");
    }
    private Cipher cipher(int mode, byte[] iv) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding"); c.init(mode,new SecretKeySpec(key(),"AES"),new GCMParameterSpec(128,iv)); return c;
    }
    public String encrypt(String secret) {
        try { byte[] iv=new byte[12]; new SecureRandom().nextBytes(iv); byte[] ct=cipher(Cipher.ENCRYPT_MODE,iv).doFinal(secret.getBytes(StandardCharsets.UTF_8)); byte[] all=new byte[iv.length+ct.length]; System.arraycopy(iv,0,all,0,iv.length); System.arraycopy(ct,0,all,iv.length,ct.length); return Base64.getEncoder().encodeToString(all); }
        catch (ResponseStatusException e) { throw e; } catch (Exception e) { throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Webhook encryption unavailable"); }
    }
    private String decrypt(String encrypted) {
        if(encrypted==null) throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Legacy subscription requires recreation");
        try { byte[] all=Base64.getDecoder().decode(encrypted); byte[] iv=java.util.Arrays.copyOfRange(all,0,12); byte[] ct=java.util.Arrays.copyOfRange(all,12,all.length); return new String(cipher(Cipher.DECRYPT_MODE,iv).doFinal(ct),StandardCharsets.UTF_8); }
        catch (ResponseStatusException e) { throw e; } catch (Exception e) { throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE,"Webhook secret unavailable"); }
    }
    public void validateTarget(String target) {
        try {
            URI u=URI.create(target); String h=u.getHost();
            if (!allowed.contains(target) || h==null || u.getUserInfo()!=null || u.getFragment()!=null || u.getQuery()!=null) throw new IllegalArgumentException();
            if (!h.matches("[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+")) throw new IllegalArgumentException();
            InetAddress address=InetAddress.getByName(h);
            boolean local=address.isLoopbackAddress();
            byte[] octets=address.getAddress(); int a=octets[0]&255, b=octets[1]&255;
            if (!local && (a==0 || a>=224 || a==100 && b>=64 && b<=127 || a==192 && b==0 || a==198 && (b==18 || b==19))) throw new IllegalArgumentException();
            if (local ? (!loopback || !h.equals("127.0.0.1") || !u.getScheme().equals("http")) : (!u.getScheme().equals("https") || address.isAnyLocalAddress() || address.isLinkLocalAddress() || address.isSiteLocalAddress() || address.isMulticastAddress())) throw new IllegalArgumentException();
        } catch (Exception e) { throw new IllegalArgumentException("Webhook target is not an explicitly allowed safe IP URL"); }
    }
    public WebhookDelivery deliver(UUID subscriptionId, String payload, String idem, WebhookDeliveryRepository deliveries, WebhookSubscriptionRepository subscriptions) {
        if(idem==null || idem.isBlank() || idem.length()>200 || payload==null || payload.length()>262144) throw new IllegalArgumentException("Idempotency-Key and bounded payload required");
        WebhookSubscription s=subscriptions.findById(subscriptionId).orElseThrow(() -> new IllegalStateException("Subscription not found"));
        validateTarget(s.targetUrl());
        String encrypted=db.queryForObject("SELECT encrypted_secret FROM webhook_subscriptions WHERE id=?",String.class,subscriptionId);
        String secret=decrypt(encrypted);
        UUID id=UUID.randomUUID(); long ts=java.time.Instant.now().getEpochSecond();
        String signature=signer.sign(id+"."+ts+"."+payload,secret);
        int inserted=db.update("INSERT INTO webhook_deliveries(id,subscription_id,event_type,payload,signature,status,attempt_count,idempotency_key,signed_timestamp) VALUES (?,?,?,CAST(? AS jsonb),?,'PENDING',0,?,?) ON CONFLICT (subscription_id,idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING",id,subscriptionId,s.eventType(),payload,signature,idem,ts);
        if(inserted==0) {
            UUID previous=db.queryForObject("SELECT id FROM webhook_deliveries WHERE subscription_id=? AND idempotency_key=?",UUID.class,subscriptionId,idem);
            Boolean same=db.queryForObject("SELECT payload = CAST(? AS jsonb) FROM webhook_deliveries WHERE id=?",Boolean.class,payload,previous);
            if(!Boolean.TRUE.equals(same)) throw new ResponseStatusException(HttpStatus.CONFLICT,"Idempotency key reused with different payload");
            return deliveries.findById(previous).orElseThrow();
        }
        for(int attempt=1;attempt<=3;attempt++) {
            Integer code=null; String outcome="ERROR";
            try {
                HttpRequest req=HttpRequest.newBuilder(URI.create(s.targetUrl())).timeout(Duration.ofSeconds(5)).header("Content-Type","application/json").header("X-Webhook-Event-Id",id.toString()).header("X-Webhook-Timestamp",Long.toString(ts)).header("X-Webhook-Signature","sha256="+signature).POST(HttpRequest.BodyPublishers.ofString(payload,StandardCharsets.UTF_8)).build();
                code=client.send(req,HttpResponse.BodyHandlers.discarding()).statusCode(); outcome=(code>=200 && code<300)?"DELIVERED":"HTTP_ERROR";
            } catch (InterruptedException e) { Thread.currentThread().interrupt(); outcome="INTERRUPTED"; }
            catch (Exception e) { outcome="ERROR"; }
            db.update("INSERT INTO webhook_delivery_attempts(delivery_id,attempt,http_status,outcome) VALUES (?,?,?,?)",id,attempt,code,outcome);
            boolean ok=outcome.equals("DELIVERED");
            db.update("UPDATE webhook_deliveries SET attempt_count=?,last_http_status=?,status=? WHERE id=?",attempt,code,ok?"DELIVERED":(attempt==3 || outcome.equals("INTERRUPTED")?"FAILED":"PENDING"),id);
            if(ok || outcome.equals("INTERRUPTED")) break;
        }
        return deliveries.findById(id).orElseThrow();
    }
}

