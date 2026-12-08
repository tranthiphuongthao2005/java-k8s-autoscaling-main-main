package com.example.autoscaledemo;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertTrue;

class LoadControllerTest {
    @Test
    void boundedCpuWorkReturnsCompletionMessage() {
        LoadController controller = new LoadController();

        String response = controller.generateBoundedCpuWork(1);

        assertTrue(response.startsWith("CPU work completed:"));
    }

    @Test
    void boundedCpuWorkClampsExcessiveDuration() {
        LoadController controller = new LoadController();

        String response = controller.generateBoundedCpuWork(Integer.MAX_VALUE);

        assertTrue(response.endsWith("in 2000 ms"));
    }
}
