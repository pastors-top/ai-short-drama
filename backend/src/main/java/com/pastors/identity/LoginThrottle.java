package com.pastors.identity;

import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;

/** Bounded, per-process throttle. Never trusts caller-supplied forwarding headers. */
@Component
final class LoginThrottle {
    private record Bucket(long until,int count) {}
    private final Map<String,Bucket> buckets=new HashMap<>();
    synchronized void check(String address,String username) {
        long now=System.currentTimeMillis();
        buckets.entrySet().removeIf(entry->entry.getValue().until()<=now);
        for (String key:new String[]{"ip:"+address,"user:"+(username==null?"":username.strip().toLowerCase(Locale.ROOT))}) {
            Bucket previous=buckets.get(key);
            if ((previous!=null && previous.count()>=10) || (previous==null && buckets.size()>=4096))
                throw AccountService.error(HttpStatus.TOO_MANY_REQUESTS,"登录尝试过于频繁，请在一分钟后重试。");
            buckets.put(key,new Bucket(previous==null?now+60_000:previous.until(),previous==null?1:previous.count()+1));
        }
    }
}
