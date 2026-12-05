package com.pastors;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/** Starts the backend API and its scheduled orchestration jobs. */
@SpringBootApplication(scanBasePackages = "com.pastors")
@org.springframework.scheduling.annotation.EnableScheduling
public class Application {

    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }
}
