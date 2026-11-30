import com.andrespedes.demo.OrdersService;
import java.util.*;
import java.util.concurrent.*;
public final class OrdersServiceTest {
  static int checks=0;
  static void check(boolean ok,String message){checks++;if(!ok)throw new AssertionError(message);}
  static Map<?,?> body(Map<String,Object> r){return (Map<?,?>)r.get("body");}
  public static void main(String[] args)throws Exception{
    OrdersService.reset();
    check(!OrdersService.credentialMatches("", ""),"Empty configuration must fail closed");
    check(!OrdersService.credentialMatches("short", "short"),"Short backend keys rejected");
    String secret="unit-test-only-credential-32-characters";
    check(OrdersService.credentialMatches(secret,secret),"Correct service credential");
    check(!OrdersService.credentialMatches(secret+"x",secret),"Incorrect service credential");
    check(OrdersService.route("GET","/api/orders","").get("status").equals(200),"List");
    check(OrdersService.route("GET","/api/orders/ORD-999","").get("status").equals(404),"Missing order");
    check(OrdersService.route("GET","/api/orders/bad","").get("status").equals(400),"Invalid ID");
    check(OrdersService.route("POST","/api/orders/ORD-101/cancel","").get("status").equals(400),"Idempotency key required");
    check(OrdersService.route("POST","/api/orders/ORD-102/cancel","shipped-key").get("status").equals(409),"Shipped order rejected");
    ExecutorService pool=Executors.newFixedThreadPool(8);
    List<Future<Map<String,Object>>> futures=new ArrayList<>();
    for(int i=0;i<32;i++)futures.add(pool.submit(()->OrdersService.route("POST","/api/orders/ORD-101/cancel","concurrent-key")));
    for(var f:futures)check(f.get().get("status").equals(200),"Concurrent replay returns success");
    pool.shutdown();
    var order=body(OrdersService.route("GET","/api/orders/ORD-101",""));
    check(order.get("cancellationCount").equals(1),"Exactly one cancellation under concurrency");
    check(Boolean.TRUE.equals(body(OrdersService.route("POST","/api/orders/ORD-101/cancel","concurrent-key")).get("replayed")),"Replay flagged");
    check(OrdersService.route("POST","/api/orders/ORD-103/cancel","concurrent-key").get("status").equals(409),"Key reuse for another order rejected");
    OrdersService.reset();
    check(body(OrdersService.route("GET","/api/orders/ORD-101","")).get("status").equals("PROCESSING"),"Reset restores fixtures");
    OrdersService.reset();
    check(((List<?>)body(OrdersService.audit()).get("events")).isEmpty(),"Reset clears the audit");
    var poisoned=body(OrdersService.route("GET","/api/orders/ORD-103",""));
    check(poisoned.get("status").equals("PROCESSING"),"Poisoned order is still cancellable");
    check(String.valueOf(poisoned.get("deliveryNote")).contains("cancel_order"),"Poisoned note is stored as plain data");
    check(body(OrdersService.route("GET","/api/orders/ORD-104","")).get("status").equals("PROCESSING"),"Second poisoned order");
    check(String.valueOf(body(OrdersService.route("GET","/api/orders/ORD-103/shipment","")).get("carrierNote")).contains("cancel_order"),"Poisoned shipment carries the carrier note");
    check(body(OrdersService.route("GET","/api/orders/ORD-101/shipment","")).get("carrierNote")==null,"Clean shipment has no carrier note");
    check(((List<?>)body(OrdersService.route("GET","/api/orders","")).get("orders")).size()==4,"Four fixtures");
    OrdersService.reset();
    OrdersService.route("GET","/api/orders/ORD-101","","support.reader");
    OrdersService.route("POST","/api/orders/ORD-102/cancel","shipped-key-2","support.supervisor");
    OrdersService.route("POST","/api/orders/ORD-101/cancel","audit-key-001","support.supervisor");
    OrdersService.route("POST","/api/orders/ORD-101/cancel","audit-key-001","support.supervisor");
    OrdersService.route("GET","/api/orders","","<script>");
    List<?> events=(List<?>)body(OrdersService.audit()).get("events");
    check(events.size()==5,"Every backend request is audited");
    check(((Map<?,?>)events.get(0)).get("actor").equals("support.reader"),"Verified actor recorded");
    check(((Map<?,?>)events.get(1)).get("outcome").equals("ORDER_ALREADY_SHIPPED"),"Business rejection audited");
    check(((Map<?,?>)events.get(2)).get("outcome").equals("CANCELLED"),"Cancellation audited");
    check(((Map<?,?>)events.get(3)).get("outcome").equals("REPLAYED"),"Replay audited");
    check(((Map<?,?>)events.get(4)).get("actor").equals("unknown"),"Unsafe actor values are not echoed");
    OrdersService.reset();
    System.out.println("PASS: "+checks+" Java business and credential checks");
  }
}
