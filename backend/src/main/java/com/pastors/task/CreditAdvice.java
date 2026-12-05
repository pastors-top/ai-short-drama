package com.pastors.task;

import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

@RestControllerAdvice
public class CreditAdvice {
    @ExceptionHandler(TaskSpecs.CreditConfirmationRequired.class)
    public ResponseEntity<Map<String, Object>> confirm(TaskSpecs.CreditConfirmationRequired e) {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(Map.of(
                "code", "CREDIT_CONFIRMATION_REQUIRED",
                "estimatedCredits", e.estimated,
                "message", "本次预计消耗 " + e.estimated.stripTrailingZeros().toPlainString() + " 积分，需要确认后再提交。"));
    }
}
