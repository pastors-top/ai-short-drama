package com.pastors.identity;

import java.util.List;
import java.util.UUID;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/accounts")
public class AccountsController {
    public record CreateAccount(String username,String displayName,String password,String role) {}
    public record UpdateAccount(String displayName,String role,Boolean enabled) {}
    public record ResetPassword(String password) {}
    private final AccountService accounts;
    public AccountsController(AccountService accounts) { this.accounts=accounts; }
    @GetMapping("") public List<AccountService.Account> list() { return accounts.accounts(); }
    @PostMapping("") @ResponseStatus(HttpStatus.CREATED) public AccountService.Account create(@RequestBody CreateAccount body,HttpServletRequest request) {
        return accounts.createAccount(AuthController.identity(request),body.username(),body.displayName(),body.password(),body.role());
    }
    @PatchMapping("/{id}") public AccountService.Account update(@PathVariable UUID id,@RequestBody UpdateAccount body,HttpServletRequest request) {
        return accounts.updateAccount(AuthController.identity(request),id,body.displayName(),body.role(),body.enabled());
    }
    @PostMapping("/{id}/password") @ResponseStatus(HttpStatus.NO_CONTENT) public void resetPassword(@PathVariable UUID id,@RequestBody ResetPassword body,HttpServletRequest request) {
        accounts.resetPassword(AuthController.identity(request),id,body.password());
    }
}
