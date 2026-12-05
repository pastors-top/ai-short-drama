package com.pastors.novel;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.*;
import org.springframework.transaction.support.TransactionTemplate;
import java.util.*;

/** Measures complete pipeline status against an existing isolated reference, without model inference. */
public final class CreationPipelinePerformanceCheck {
    public static void main(String[] args){
        if(!args[0].startsWith("jdbc:postgresql://127.0.0.1:15439/creation_api"))throw new IllegalArgumentException("Isolated acceptance database required");
        var source=new DriverManagerDataSource(args[0],"postgres","");var db=new JdbcTemplate(source);var tx=new TransactionTemplate(new DataSourceTransactionManager(source));
        UUID ref=UUID.fromString(args[1]),project=db.queryForObject("SELECT project_id FROM rw_references WHERE id=?",UUID.class,ref);var service=new ReferenceWorkbenchService(db,new ObjectMapper(),"unused-status-only");
        for(int i=0;i<5;i++){long start=System.nanoTime();Map<String,Object> result=tx.execute(status->service.creationPipeline(project));long millis=(System.nanoTime()-start)/1_000_000;System.out.println("pipelineStatus iteration="+i+" milliseconds="+millis+" blocks="+((Map<?,?>)result.get("analysis")).get("total"));if(millis>4000)throw new AssertionError("Pipeline status exceeds 4 seconds");}
    }
}
