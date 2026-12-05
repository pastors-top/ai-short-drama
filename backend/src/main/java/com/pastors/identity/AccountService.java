package com.pastors.identity;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

@Service
public class AccountService implements ApplicationRunner {
    public record Account(UUID id, String username, String displayName, String role, boolean enabled,
                          Instant createdAt, Instant lastLoginAt) {}
    public record Identity(Account account, String sessionDigest, String csrfToken, String scope) {
        public boolean interactive() { return sessionDigest != null; }
    }
    public record Login(String cookie, String csrfToken, Account user) {}
    public record ApiToken(UUID id, String name, String prefix, String scope, Instant createdAt,
                           Instant expiresAt, Instant lastUsedAt, Instant revokedAt) {}
    public record CreatedToken(ApiToken token, String secret) {}
    private final JdbcTemplate db;
    private final TransactionTemplate transactions;
    private final String bootstrapUsername, bootstrapPassword;
    private final String dummyHash = PasswordHash.encode(PasswordHash.random());
    public AccountService(JdbcTemplate db, TransactionTemplate transactions,
            @Value("${PLATFORM_ADMIN_USERNAME:admin}") String username,
            @Value("${PLATFORM_ADMIN_PASSWORD:}") String password) {
        this.db = db; this.transactions = transactions; this.bootstrapUsername = username; this.bootstrapPassword = password;
    }
    @Override public void run(ApplicationArguments args) {
        if (bootstrapPassword.isEmpty()) return;
        transactions.executeWithoutResult(status -> {
            adminLock();
            if (!configured()) insertAccount(bootstrapUsername, bootstrapUsername, bootstrapPassword, "ADMIN");
        });
    }
    public boolean configured() { return db.queryForObject("select count(*) from platform_accounts", Long.class) > 0; }
    private static Instant instant(ResultSet rs, String column) throws SQLException {
        var value = rs.getTimestamp(column); return value == null ? null : value.toInstant();
    }
    private static Account account(ResultSet rs, int row) throws SQLException {
        return new Account(rs.getObject("id", UUID.class), rs.getString("username"), rs.getString("display_name"),
            rs.getString("role"), rs.getBoolean("enabled"), instant(rs,"created_at"), instant(rs,"last_login_at"));
    }
    private static ApiToken token(ResultSet rs, int row) throws SQLException {
        return new ApiToken(rs.getObject("id", UUID.class),rs.getString("name"),rs.getString("prefix"),rs.getString("scope"),
            instant(rs,"created_at"),instant(rs,"expires_at"),instant(rs,"last_used_at"),instant(rs,"revoked_at"));
    }
    static ResponseStatusException error(HttpStatus status, String text) { return new ResponseStatusException(status, text); }
    private static void password(String value) {
        if (value == null || value.length() < 12 || value.length() > 128 || value.isBlank())
            throw error(HttpStatus.BAD_REQUEST,"密码长度应为 12–128 个字符，不能全为空格。");
    }
    private static String label(String value) {
        if (value == null || value.isBlank() || value.strip().length() > 80) throw error(HttpStatus.BAD_REQUEST,"名称长度应为 1–80 个字符。");
        return value.strip();
    }
    private static void role(String role) {
        if (!List.of("ADMIN","MEMBER").contains(role == null ? "" : role)) throw error(HttpStatus.BAD_REQUEST,"无效的账号角色。");
    }
    private void adminLock() { db.execute("select pg_advisory_xact_lock(8291112)"); }
    private Account get(UUID id) {
        return db.query("select * from platform_accounts where id=?", AccountService::account,id).stream().findFirst()
            .orElseThrow(() -> error(HttpStatus.NOT_FOUND,"账号不存在。"));
    }
    private Account lock(UUID id) {
        return db.query("select * from platform_accounts where id=? for update", AccountService::account,id).stream().findFirst()
            .orElseThrow(() -> error(HttpStatus.UNAUTHORIZED,"会话已失效，请重新登录。"));
    }
    // Recheck inside the write transaction, so a concurrent disable/demotion cannot authorize a later mutation.
    private void requireSession(Identity actor, boolean admin) {
        Account current = lock(actor.account().id());
        boolean live = actor.interactive() && db.queryForObject("select count(*) from platform_sessions where digest=? and expires_at>now()",Long.class,actor.sessionDigest()) > 0;
        if (!live || !current.enabled()) throw error(HttpStatus.UNAUTHORIZED,"会话已失效，请重新登录。");
        if (admin && !current.role().equals("ADMIN")) throw error(HttpStatus.FORBIDDEN,"需要管理员权限。");
    }
    @Transactional public Login login(String username, String password) {
        String normalized = username == null ? "" : username.strip().toLowerCase(Locale.ROOT);
        var rows = db.queryForList("select * from platform_accounts where username=? for update",normalized);
        String hash = rows.isEmpty() ? dummyHash : (String)rows.getFirst().get("password_hash");
        boolean valid = PasswordHash.matches(password,hash);
        if (!valid || rows.isEmpty() || !Boolean.TRUE.equals(rows.getFirst().get("enabled")))
            throw error(HttpStatus.UNAUTHORIZED,"账号或密码错误，或账号已停用。");
        UUID id = (UUID)rows.getFirst().get("id");
        // Remove expired sessions and bound each account to its 20 most recent sessions.
        db.update("delete from platform_sessions where expires_at<=now()");
        db.update("delete from platform_sessions where digest in (select digest from platform_sessions where account_id=? order by created_at desc offset 19)",id);
        String cookie = PasswordHash.random(), csrf = PasswordHash.random();
        db.update("insert into platform_sessions(digest,account_id,csrf_token,expires_at) values(?,?,?,now()+interval '12 hours')",PasswordHash.digest(cookie),id,csrf);
        db.update("update platform_accounts set last_login_at=now() where id=?",id);
        return new Login(cookie,csrf,get(id));
    }
    public Identity authenticateSession(String raw) {
        if (raw == null || raw.length() != 43) return null;
        String digest = PasswordHash.digest(raw);
        return db.query("select a.*,s.csrf_token from platform_sessions s join platform_accounts a on a.id=s.account_id where s.digest=? and s.expires_at>now() and a.enabled",
            (rs,n)->new Identity(account(rs,n),digest,rs.getString("csrf_token"),"WRITE"),digest).stream().findFirst().orElse(null);
    }
    public Identity authenticateToken(String raw) {
        if (raw == null || !raw.startsWith("asd_") || raw.length()!=47) return null;
        String digest = PasswordHash.digest(raw);
        var found = db.query("select a.*,t.scope from platform_api_tokens t join platform_accounts a on a.id=t.account_id where t.digest=? and t.revoked_at is null and t.expires_at>now() and a.enabled",
            (rs,n)->new Identity(account(rs,n),null,null,rs.getString("scope")),digest).stream().findFirst().orElse(null);
        if (found != null) db.update("update platform_api_tokens set last_used_at=now() where digest=? and (last_used_at is null or last_used_at<now()-interval '1 minute')",digest);
        return found;
    }
    public void logout(Identity actor) { db.update("delete from platform_sessions where digest=?",actor.sessionDigest()); }
    @Transactional public void changePassword(Identity actor, String current, String next) {
        requireSession(actor,false);
        String hash = db.queryForObject("select password_hash from platform_accounts where id=?",String.class,actor.account().id());
        if (!PasswordHash.matches(current,hash)) throw error(HttpStatus.BAD_REQUEST,"当前密码不正确。");
        password(next);
        if (current.equals(next)) throw error(HttpStatus.BAD_REQUEST,"新密码不能与当前密码相同。");
        reset(actor.account().id(),next);
    }
    public List<Account> accounts() { return db.query("select * from platform_accounts order by created_at,id",AccountService::account); }
    @Transactional public Account createAccount(Identity actor, String username, String displayName, String password, String role) {
        adminLock(); requireSession(actor,true);
        return insertAccount(username,displayName,password,role);
    }
    private Account insertAccount(String username,String displayName,String password,String role) {
        String normalized = username == null ? "" : username.strip().toLowerCase(Locale.ROOT);
        if (!normalized.matches("[a-z0-9][a-z0-9_.-]{2,63}")) throw error(HttpStatus.BAD_REQUEST,"账号应为 3–64 位字母、数字、点、横线或下划线，以字母或数字开头。");
        password(password); role(role); String name=label(displayName);
        if (db.queryForObject("select count(*) from platform_accounts where username=?",Long.class,normalized)>0) throw error(HttpStatus.CONFLICT,"该账号已存在。");
        UUID id=UUID.randomUUID();
        db.update("insert into platform_accounts(id,username,display_name,password_hash,role) values(?,?,?,?,?)",id,normalized,name,PasswordHash.encode(password),role);
        return get(id);
    }
    @Transactional public Account updateAccount(Identity actor, UUID id, String displayName, String role, Boolean enabled) {
        adminLock(); requireSession(actor,true); Account target=get(id); lock(id);
        role(role); String name=label(displayName);
        if (enabled==null) throw error(HttpStatus.BAD_REQUEST,"必须指定账号状态。");
        if (target.enabled() && target.role().equals("ADMIN") && (!enabled || !role.equals("ADMIN")) &&
            db.queryForObject("select count(*) from platform_accounts where enabled and role='ADMIN'",Long.class)<=1)
            throw error(HttpStatus.CONFLICT,"至少保留一个启用的管理员账号。");
        db.update("update platform_accounts set display_name=?,role=?,enabled=?,updated_at=now() where id=?",name,role,enabled,id);
        if (!enabled || !target.role().equals(role)) revokeAll(id);
        return get(id);
    }
    @Transactional public void resetPassword(Identity actor, UUID id, String password) {
        adminLock(); requireSession(actor,true); get(id); lock(id); password(password); reset(id,password);
    }
    private void reset(UUID id,String password) {
        db.update("update platform_accounts set password_hash=?,updated_at=now() where id=?",PasswordHash.encode(password),id);
        revokeAll(id);
    }
    private void revokeAll(UUID id) {
        db.update("delete from platform_sessions where account_id=?",id);
        db.update("update platform_api_tokens set revoked_at=now() where account_id=? and revoked_at is null",id);
    }
    public List<ApiToken> tokens(Identity actor) {
        return db.query("select * from platform_api_tokens where account_id=? order by created_at desc,id",AccountService::token,actor.account().id());
    }
    @Transactional public CreatedToken createToken(Identity actor,String name,String scope,Integer days) {
        requireSession(actor,false); name=label(name);
        if (!List.of("READ","WRITE").contains(scope==null?"":scope) || days==null || days<1 || days>365)
            throw error(HttpStatus.BAD_REQUEST,"令牌权限必须为 READ 或 WRITE，有效期应为 1–365 天。");
        if (db.queryForObject("select count(*) from platform_api_tokens where account_id=? and revoked_at is null and expires_at>now()",Long.class,actor.account().id())>=50)
            throw error(HttpStatus.CONFLICT,"最多保留 50 个有效令牌，请先撤销不再使用的令牌。");
        String secret="asd_"+PasswordHash.random(); UUID id=UUID.randomUUID();
        db.update("insert into platform_api_tokens(id,account_id,name,prefix,digest,scope,expires_at) values(?,?,?,?,?,?,now()+make_interval(days=>?))",
            id,actor.account().id(),name,secret.substring(0,12),PasswordHash.digest(secret),scope,days);
        return new CreatedToken(db.queryForObject("select * from platform_api_tokens where id=?",AccountService::token,id),secret);
    }
    @Transactional public void revokeToken(Identity actor, UUID id) {
        requireSession(actor,false);
        if (db.update("update platform_api_tokens set revoked_at=coalesce(revoked_at,now()) where id=? and account_id=?",id,actor.account().id())==0)
            throw error(HttpStatus.NOT_FOUND,"令牌不存在。");
    }
}
