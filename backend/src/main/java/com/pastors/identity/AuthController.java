package com.pastors.identity;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseCookie;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/auth")
public class AuthController {
    public record Credentials(String username,String password) {}
    public record PasswordChange(String currentPassword,String newPassword) {}
    public record TokenRequest(String name,String scope,Integer expiresInDays) {}
    public record Session(AccountService.Account user,String csrfToken) {}
    private final AccountService accounts;
    private final LoginThrottle throttle;
    private final boolean secureCookie;
    public AuthController(AccountService accounts,LoginThrottle throttle,@Value("${PLATFORM_COOKIE_SECURE:false}") boolean secureCookie) {
        this.accounts=accounts; this.throttle=throttle; this.secureCookie=secureCookie;
    }
    static AccountService.Identity identity(HttpServletRequest request) {
        return (AccountService.Identity)request.getAttribute(UserAuthenticationFilter.IDENTITY);
    }
    private void cookie(HttpServletRequest request,HttpServletResponse response,String value,boolean clear) {
        response.addHeader("Set-Cookie",ResponseCookie.from(UserAuthenticationFilter.COOKIE,value).httpOnly(true)
            .secure(secureCookie || request.isSecure()).sameSite("Strict").path("/")
            .maxAge(clear?Duration.ZERO:Duration.ofHours(12)).build().toString());
    }
    @GetMapping("/status") public Map<String,Boolean> status() { return Map.of("configured",accounts.configured()); }
    @PostMapping(value="/login",consumes="application/json") public Session login(@RequestBody Credentials body,HttpServletRequest request,HttpServletResponse response) {
        if (body.username()==null || body.username().length()>64 || body.password()==null || body.password().length()>128)
            throw AccountService.error(HttpStatus.BAD_REQUEST,"请输入有效的账号和密码。");
        throttle.check(request.getRemoteAddr(),body.username());
        var login=accounts.login(body.username(),body.password());
        if (request.getCookies()!=null) for (var old:request.getCookies()) if (old.getName().equals(UserAuthenticationFilter.COOKIE)) {
            var previous=accounts.authenticateSession(old.getValue()); if(previous!=null) accounts.logout(previous);
        }
        cookie(request,response,login.cookie(),false);
        return new Session(login.user(),login.csrfToken());
    }
    @GetMapping("/session") public Session session(HttpServletRequest request) {
        var actor=identity(request); return new Session(actor.account(),actor.csrfToken());
    }
    @PostMapping("/logout") @ResponseStatus(HttpStatus.NO_CONTENT) public void logout(HttpServletRequest request,HttpServletResponse response) {
        accounts.logout(identity(request)); cookie(request,response,"",true);
    }
    @PostMapping("/password") @ResponseStatus(HttpStatus.NO_CONTENT) public void password(@RequestBody PasswordChange body,HttpServletRequest request,HttpServletResponse response) {
        accounts.changePassword(identity(request),body.currentPassword(),body.newPassword()); cookie(request,response,"",true);
    }
    @GetMapping("/tokens") public List<AccountService.ApiToken> tokens(HttpServletRequest request) { return accounts.tokens(identity(request)); }
    @PostMapping("/tokens") @ResponseStatus(HttpStatus.CREATED) public AccountService.CreatedToken createToken(@RequestBody TokenRequest body,HttpServletRequest request) {
        return accounts.createToken(identity(request),body.name(),body.scope(),body.expiresInDays());
    }
    @DeleteMapping("/tokens/{id}") @ResponseStatus(HttpStatus.NO_CONTENT) public void revokeToken(@PathVariable UUID id,HttpServletRequest request) { accounts.revokeToken(identity(request),id); }
}
