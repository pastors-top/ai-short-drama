package com.pastors.novel;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/** Repairs missed after-commit callbacks after restart; failed/paused runs are never retried. */
@Component
public final class CreationRunScheduler {
    private final ReferenceWorkbenchService workbench;
    public CreationRunScheduler(ReferenceWorkbenchService workbench){this.workbench=workbench;}
    @Scheduled(fixedDelayString="${app.creation-run.reconcile-delay-ms:5000}")
    public void reconcile(){workbench.reconcileCreationRuns();}
}
