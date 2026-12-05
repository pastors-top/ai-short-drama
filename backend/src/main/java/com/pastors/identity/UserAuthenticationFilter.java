package com.pastors.identity;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Set;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;

/** Worker authentication remains independent. API tokens cannot administer credentials. */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class UserAuthenticationFilter extends OncePerRequestFilter {
    public static final String COOKIE = "studio_session", IDENTITY = "studio.identity";
    private final AccountService accounts;
    private static final Set<String> SAFE = Set.of("GET", "HEAD", "OPTIONS");
    public UserAuthenticationFilter(AccountService accounts) { this.accounts = accounts; }
    private static void reject(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status); response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write("{\"message\":\"" + message + "\"}");
    }
    @Override protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        if (request.getRequestURI().contains(";")) { reject(response,400,"不支持带路径参数的请求。"); return; }
        String path = request.getServletPath();
        if ((!path.equals("/api/v1") && !path.startsWith("/api/v1/")) || path.startsWith("/api/v1/worker/")) {
            chain.doFilter(request, response); return;
        }
        response.setHeader("Cache-Control","no-store");
        response.setHeader("X-Content-Type-Options","nosniff");
        if (path.equals("/api/v1/auth/status") || path.equals("/api/v1/auth/login")) {
            if (!SAFE.contains(request.getMethod()) && (!"1".equals(request.getHeader("X-Studio-Login")) || "cross-site".equals(request.getHeader("Sec-Fetch-Site")))) {
                reject(response,403,"登录请求校验失败。"); return;
            }
            chain.doFilter(request,response); return;
        }
        String header = request.getHeader("Authorization");
        AccountService.Identity identity = null;
        if (header != null) {
            if (header.startsWith("Bearer ")) identity = accounts.authenticateToken(header.substring(7));
        } else if (request.getCookies() != null) {
            for (var cookie : request.getCookies()) if (cookie.getName().equals(COOKIE)) identity = accounts.authenticateSession(cookie.getValue());
        }
        if (identity == null) { reject(response,401,"登录已失效，请重新登录。"); return; }
        boolean credentialRoute = path.startsWith("/api/v1/auth/") || path.equals("/api/v1/accounts") || path.startsWith("/api/v1/accounts/");
        if (credentialRoute && !identity.interactive()) { reject(response,403,"账号和令牌管理需要通过账号密码登录。"); return; }
        if ((path.equals("/api/v1/accounts") || path.startsWith("/api/v1/accounts/")) && !identity.account().role().equals("ADMIN")) {
            reject(response,403,"需要管理员权限。"); return;
        }
        if (!SAFE.contains(request.getMethod())) {
            if (identity.interactive()) {
                String csrf = request.getHeader("X-CSRF-Token");
                if (csrf == null || "cross-site".equals(request.getHeader("Sec-Fetch-Site")) || !MessageDigest.isEqual(identity.csrfToken().getBytes(StandardCharsets.UTF_8),csrf.getBytes(StandardCharsets.UTF_8))) {
                    reject(response,403,"会话校验失败，请刷新页面后重试。"); return;
                }
            } else if (!identity.scope().equals("WRITE")) { reject(response,403,"此令牌为只读权限。"); return; }
        }
        request.setAttribute(IDENTITY,identity);
        chain.doFilter(request, response);
    }
}

