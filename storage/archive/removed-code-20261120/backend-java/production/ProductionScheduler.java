package com.pastors.production;
import java.util.UUID;
import org.slf4j.LoggerFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
public class ProductionScheduler {
    private final JdbcTemplate db; private final ProductionService service;
    public ProductionScheduler(JdbcTemplate db,ProductionService service){this.db=db;this.service=service;}
    @Scheduled(fixedDelay=2000)
    public void advance() {
        UUID cursor=new UUID(0,0);
        while(true) {
            var batch=db.queryForList("SELECT id,project_id FROM production_runs WHERE state='RUNNING' AND id>? ORDER BY id LIMIT 100",cursor);
            for(var r:batch) {
                try { service.advance((UUID)r.get("project_id"),(UUID)r.get("id")); }
                catch(Exception e) { LoggerFactory.getLogger(getClass()).error("Production advancement failed for {}",r.get("id"),e); }
                cursor=(UUID)r.get("id");
            }
            if(batch.size()<100)return;
        }
    }
}
