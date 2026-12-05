import java.nio.file.*;
import com.fasterxml.jackson.databind.*;
import com.pastors.script.ScriptGenerationController;
public class M3Vector {
 public static void main(String[] args)throws Exception {
  JsonNode v=new ObjectMapper().readTree(Files.readString(Path.of(args[0])));
  String actual=ScriptGenerationController.digest(v.path("snapshot"));
  if(!actual.equals(v.path("sha256").asText()))throw new AssertionError(actual);
  System.out.println("PASS Java fixed SHA-256 vector: "+actual);
 }
}
