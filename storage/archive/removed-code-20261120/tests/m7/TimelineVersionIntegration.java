import com.fasterxml.jackson.databind.ObjectMapper;
import com.pastors.timeline.TimelineVersionService;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

public class TimelineVersionIntegration {
    static void check(boolean b, String message) { if (!b) throw new AssertionError(message); }
    public static void main(String[] args) throws Exception {
        var ds = new DriverManagerDataSource(args[0], "postgres", "");
        var jdbc = new JdbcTemplate(ds);
        var tx = new TransactionTemplate(new DataSourceTransactionManager(ds));
        var mapper = new ObjectMapper();
        var service = new TimelineVersionService(jdbc, mapper);
        var project = UUID.randomUUID(); var other = UUID.randomUUID();
        var script = UUID.randomUUID(); var asset = UUID.randomUUID(); var foreignAsset = UUID.randomUUID();
        jdbc.update("INSERT INTO projects VALUES (?),(?)", project, other);
        jdbc.update("INSERT INTO scripts VALUES (?,?)", script, project);
        jdbc.update("INSERT INTO slice_assets VALUES (?,?,?,?,?),(?,?,?,?,?)", asset, project, "a.mp4", "a".repeat(64), "video/mp4", foreignAsset, other, "b.mp4", "b".repeat(64), "video/mp4");
        var snapshot = mapper.readTree("{\"width\":160,\"height\":120,\"fps\":25,\"sample_rate\":48000,\"clips\":[{\"asset_id\":\""+asset+"\",\"kind\":\"VIDEO\",\"source_in_ms\":0,\"source_out_ms\":2000,\"timeline_start_ms\":0}]}");
        var first = tx.execute(s -> service.create(project, script, null, snapshot));
        check(first.version() == 1 && service.get(project, first.id()).snapshot().equals(first.snapshot()), "snapshot round trip");
        try { service.get(other, first.id()); throw new AssertionError("cross-project read"); } catch (ResponseStatusException expected) {}
        try { tx.execute(s -> service.create(other, script, null, snapshot)); throw new AssertionError("cross-project script"); } catch (ResponseStatusException expected) {}
        var foreign = mapper.readTree(snapshot.toString().replace(asset.toString(), foreignAsset.toString()));
        try { tx.execute(s -> service.create(project, script, first.id(), foreign)); throw new AssertionError("cross-project asset"); } catch (ResponseStatusException expected) {}
        try { jdbc.update("UPDATE timeline_versions SET version=99 WHERE id=?", first.id()); throw new AssertionError("mutable snapshot"); } catch (org.springframework.dao.DataAccessException expected) {}
        try { jdbc.update("DELETE FROM timeline_version_assets WHERE timeline_version_id=?", first.id()); throw new AssertionError("mutable manifest"); } catch (org.springframework.dao.DataAccessException expected) {}
        var pool = Executors.newFixedThreadPool(2); var gate = new CountDownLatch(1); var success = new AtomicInteger(); var conflict = new AtomicInteger();
        Callable<Void> edit = () -> { gate.await(); try { tx.execute(s -> service.create(project, script, first.id(), snapshot)); success.incrementAndGet(); } catch (ResponseStatusException ex) { if (ex.getStatusCode().value() == 409) conflict.incrementAndGet(); else throw ex; } return null; };
        var a = pool.submit(edit); var b = pool.submit(edit); gate.countDown(); a.get(); b.get(); pool.shutdown();
        check(success.get() == 1 && conflict.get() == 1, "optimistic concurrent edit");
        check(jdbc.queryForObject("SELECT COUNT(*) FROM timeline_versions", Integer.class) == 2, "version count");
        check(jdbc.queryForObject("SELECT sha256 FROM timeline_version_assets WHERE timeline_version_id=?", String.class, first.id()).equals("a".repeat(64)), "fixed asset digest");
        System.out.println("M7 timeline integration checks passed");
    }
}
