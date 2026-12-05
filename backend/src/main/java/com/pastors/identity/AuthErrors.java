package com.pastors.identity;

import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ResponseStatusException;

@RestControllerAdvice(assignableTypes={AuthController.class,AccountsController.class})
public class AuthErrors {
    @ExceptionHandler(ResponseStatusException.class)
    public ResponseEntity<Map<String,String>> status(ResponseStatusException error) {
        var response=ResponseEntity.status(error.getStatusCode());
        if (error.getStatusCode().value()==429) response.header("Retry-After","60");
        return response.body(Map.of("message",error.getReason()==null?"请求失败。":error.getReason()));
    }
}
