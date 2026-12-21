package com.it.security;

import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.concurrent.Semaphore;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.core.io.buffer.DataBufferLimitException;
import org.springframework.core.io.buffer.DataBufferUtils;
import org.springframework.http.HttpCookie;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.reactive.ReactorClientHttpConnector;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.reactive.function.client.ClientResponse;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;
import reactor.netty.http.client.HttpClient;

/** 仅转发固定知识库路由。隔离浏览器的其他凭证，限制请求体及并发，保持事件流实时传输。 */
@RestController
@RequestMapping("/api")
public class KnowledgeGateway {
    private static final int FILE_LIMIT = 5 * 1024 * 1024;
    private static final int JSON_LIMIT = 24 * 1024;
    private static final String SESSION = "seckb_session";
    private final Semaphore slots = new Semaphore(24);
    private final WebClient service;

    public KnowledgeGateway(@Value("${knowledge.service-url}") String serviceUrl) {
        URI uri = URI.create(serviceUrl);
        if (uri.getHost() == null || uri.getUserInfo() != null || uri.getQuery() != null
                || !("http".equals(uri.getScheme()) || "https".equals(uri.getScheme()))) {
            throw new IllegalArgumentException("请配置合法的知识服务地址");
        }
        var client = HttpClient.create().responseTimeout(Duration.ofSeconds(100));
        service = WebClient.builder().baseUrl(serviceUrl)
                .clientConnector(new ReactorClientHttpConnector(client)).build();
    }

    @GetMapping({"/health", "/knowledge", "/knowledge/{id:[a-z0-9-]+}"})
    @SuppressWarnings("unused")
    public Mono<Void> read(ServerHttpRequest request, ServerHttpResponse response) {
        return forward(request, response);
    }

    @DeleteMapping("/knowledge/{id:[a-z0-9-]+}")
    public Mono<Void> delete(ServerHttpRequest request, ServerHttpResponse response) {
        return forward(request, response);
    }

    @PostMapping({"/knowledge", "/ask", "/ask/stream"})
    public Mono<Void> write(ServerHttpRequest request, ServerHttpResponse response) {
        return forward(request, response);
    }

    private Mono<Void> forward(ServerHttpRequest request, ServerHttpResponse response) {
        String path = request.getURI().getRawPath();
        if (!path.matches("/api/(?:knowledge(?:/[a-z0-9-]{1,64})?|ask(?:/stream)?|health)")) {
            return error(response, HttpStatus.NOT_FOUND, "未知接口");
        }
        if (!sameOrigin(request.getHeaders())) {
            return error(response, HttpStatus.FORBIDDEN, "请从本站发起请求");
        }
        int limit = path.equals("/api/knowledge") ? FILE_LIMIT : JSON_LIMIT;
        if (request.getHeaders().getContentLength() > limit) {
            return error(response, HttpStatus.PAYLOAD_TOO_LARGE, "请求内容过大");
        }
        if (!slots.tryAcquire()) {
            return error(response, HttpStatus.TOO_MANY_REQUESTS, "当前请求较多，请稍后重试");
        }
        return Mono.defer(() -> {
            var upstream = service.method(request.getMethod()).uri(path);
            HttpCookie session = request.getCookies().getFirst(SESSION);
            if (session != null && session.getValue().matches("[a-zA-Z0-9_-]{43}")) {
                upstream.cookie(SESSION, session.getValue());
            }
            if (request.getMethod() != HttpMethod.POST) {
                return upstream.exchangeToMono(result -> transfer(result, response));
            }
            String fileName = request.getHeaders().getFirst("X-File-Name");
            if (fileName != null && path.equals("/api/knowledge")) {
                upstream.header("X-File-Name", fileName);
            }
            var type = request.getHeaders().getContentType();
            if (type != null) upstream.contentType(type);
            return DataBufferUtils.join(request.getBody(), limit)
                    .map(KnowledgeGateway::copyBytes)
                    .defaultIfEmpty(new byte[0])
                    .flatMap(bytes -> upstream.bodyValue(bytes)
                            .exchangeToMono(result -> transfer(result, response)));
        }).timeout(Duration.ofSeconds(110))
          .onErrorResume(DataBufferLimitException.class,
                  ex -> error(response, HttpStatus.PAYLOAD_TOO_LARGE, "请求内容过大"))
          .onErrorResume(ex -> error(response, HttpStatus.BAD_GATEWAY, "知识服务暂时不可用"))
          .doFinally(signal -> slots.release());
    }

    private static byte[] copyBytes(DataBuffer data) {
        try {
            byte[] result = new byte[data.readableByteCount()];
            data.read(result);
            return result;
        } finally {
            DataBufferUtils.release(data);
        }
    }

    private static Mono<Void> transfer(ClientResponse source, ServerHttpResponse target) {
        target.setStatusCode(source.statusCode());
        var headers = target.getHeaders();
        headers.set("X-Content-Type-Options", "nosniff");
        headers.setCacheControl("no-store");
        source.headers().contentType().ifPresent(headers::setContentType);
        source.headers().header(HttpHeaders.SET_COOKIE).stream()
                .filter(cookie -> cookie.startsWith(SESSION + "="))
                .forEach(cookie -> headers.add(HttpHeaders.SET_COOKIE, cookie));
        var chunks = source.bodyToFlux(DataBuffer.class);
        if (MediaType.TEXT_EVENT_STREAM.isCompatibleWith(headers.getContentType())) {
            headers.set("X-Accel-Buffering", "no");
            return target.writeAndFlushWith(chunks.map(Mono::just));
        }
        return target.writeWith(chunks);
    }

    private static boolean sameOrigin(HttpHeaders headers) {
        if ("cross-site".equalsIgnoreCase(headers.getFirst("Sec-Fetch-Site"))) return false;
        String origin = headers.getOrigin();
        if (origin == null) return true;
        try {
            String authority = URI.create(origin).getRawAuthority();
            return authority != null && authority.equalsIgnoreCase(headers.getFirst(HttpHeaders.HOST));
        } catch (IllegalArgumentException invalid) {
            return false;
        }
    }

    private static Mono<Void> error(ServerHttpResponse response, HttpStatus status, String message) {
        if (response.isCommitted()) return response.setComplete();
        response.setStatusCode(status);
        response.getHeaders().setContentType(MediaType.APPLICATION_JSON);
        byte[] body = ("{\"detail\":\"" + message + "\"}").getBytes(StandardCharsets.UTF_8);
        return response.writeWith(Mono.just(response.bufferFactory().wrap(body)));
    }
}
