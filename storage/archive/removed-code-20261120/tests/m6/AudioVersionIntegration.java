import com.fasterxml.jackson.databind.ObjectMapper;
import com.pastors.audio.AudioVersionService;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DataSourceTransactionManager;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

public class AudioVersionIntegration {
 static void check(boolean b,String message) { if(!b) throw new AssertionError(message); }
 public static void main(String[] args) throws Exception {
  var ds = new DriverManagerDataSource(args[0],"postgres",""); var jdbc = new JdbcTemplate(ds);
  var tx = new TransactionTemplate(new DataSourceTransactionManager(ds)); var mapper = new ObjectMapper(); var svc = new AudioVersionService(jdbc,mapper);
  var project=UUID.randomUUID(); var other=UUID.randomUUID(); var novel=UUID.randomUUID(); var character=UUID.randomUUID(); var script=UUID.randomUUID(); var episode=UUID.randomUUID(); var scene=UUID.randomUUID();
  jdbc.update("INSERT INTO projects VALUES (?),(?)", project,other); jdbc.update("INSERT INTO novels VALUES (?,?)",novel,project); jdbc.update("INSERT INTO characters VALUES (?,?)",character,novel);
  jdbc.update("INSERT INTO scripts VALUES (?,?)",script,project); jdbc.update("INSERT INTO episodes VALUES (?,?)",episode,script); jdbc.update("INSERT INTO scenes VALUES (?,?)",scene,episode);
  var settings=mapper.readTree("{}"); var voice=tx.execute(s->svc.createVoice(project,character,null,"Huihui",settings));
  check(svc.getVoice(project,voice.id()).voiceId().equals("Huihui"),"voice read");
  try { tx.execute(s->svc.createVoice(other,character,null,"Huihui",settings)); throw new AssertionError("cross-project character"); } catch(ResponseStatusException expected) {}
  var cues=mapper.readTree("[{\"start_ms\":10,\"end_ms\":800,\"text\":\"你好\",\"speaker_id\":\""+character+"\"}]");
  var first=tx.execute(s->svc.createSubtitle(project,scene,null,cues)); check(svc.getSubtitle(project,first.id()).cues().equals(cues),"cue read");
  try { svc.getSubtitle(other,first.id()); throw new AssertionError("cross-project read"); } catch(ResponseStatusException expected) {}
  try { jdbc.update("UPDATE subtitle_track_versions SET cues='[]' WHERE id=?",first.id()); throw new AssertionError("mutable subtitle"); } catch(org.springframework.dao.DataAccessException expected) {}
  var gate=new CountDownLatch(1); var pool=Executors.newFixedThreadPool(2); var success=new AtomicInteger(); var conflict=new AtomicInteger();
  Callable<Void> edit=()->{gate.await(); try {tx.execute(s->svc.createSubtitle(project,scene,first.id(),cues));success.incrementAndGet();} catch(ResponseStatusException e) {if(e.getStatusCode().value()==409) conflict.incrementAndGet();else throw e;} return null;};
  var a=pool.submit(edit);var b=pool.submit(edit);gate.countDown();a.get();b.get();pool.shutdown();check(success.get()==1 && conflict.get()==1,"concurrent edit");
  System.out.println("M6 audio version integration checks passed");
 }
}
