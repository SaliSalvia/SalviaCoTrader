package com.example

import com.example.data.remote.AuthInterceptor
import okhttp3.Call
import okhttp3.Connection
import okhttp3.Interceptor
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.util.concurrent.TimeUnit

/**
 * Verifies the OkHttp interceptor that attaches `Authorization: Bearer <token>`
 * to every REST and SSE request (Phase 1, step 4.1).
 */
class AuthInterceptorTest {

    private class CapturingChain(private val original: Request) : Interceptor.Chain {
        var captured: Request? = null

        override fun request(): Request = original

        override fun proceed(request: Request): Response {
            captured = request
            return Response.Builder()
                .request(request)
                .protocol(Protocol.HTTP_1_1)
                .code(200)
                .message("OK")
                .build()
        }

        override fun connection(): Connection? = null

        override fun call(): Call = throw UnsupportedOperationException("not needed for this test")

        override fun connectTimeoutMillis(): Int = 0

        override fun withConnectTimeout(timeout: Int, unit: TimeUnit): Interceptor.Chain = this

        override fun readTimeoutMillis(): Int = 0

        override fun withReadTimeout(timeout: Int, unit: TimeUnit): Interceptor.Chain = this

        override fun writeTimeoutMillis(): Int = 0

        override fun withWriteTimeout(timeout: Int, unit: TimeUnit): Interceptor.Chain = this
    }

    @Test
    fun adds_bearer_header_to_rest_and_sse_requests() {
        val interceptor = AuthInterceptor { "secret-token-123" }

        val restChain = CapturingChain(
            Request.Builder().url("https://api.example.ir/api/v1/portfolio").build()
        )
        interceptor.intercept(restChain)
        assertEquals("Bearer secret-token-123", restChain.captured?.header("Authorization"))

        val sseChain = CapturingChain(
            Request.Builder()
                .url("https://api.example.ir/api/v1/hot-picks/stream?force=true")
                .header("Accept", "text/event-stream")
                .build()
        )
        interceptor.intercept(sseChain)
        assertEquals("Bearer secret-token-123", sseChain.captured?.header("Authorization"))
        assertEquals("text/event-stream", sseChain.captured?.header("Accept"))
    }

    @Test
    fun empty_token_leaves_request_unchanged() {
        val interceptor = AuthInterceptor { "   " }
        val chain = CapturingChain(Request.Builder().url("https://api.example.ir/api/v1/portfolio").build())
        interceptor.intercept(chain)
        assertNull(chain.captured?.header("Authorization"))
    }

    @Test
    fun does_not_override_an_existing_authorization_header() {
        val interceptor = AuthInterceptor { "new-token" }
        val chain = CapturingChain(
            Request.Builder()
                .url("https://api.example.ir/api/v1/portfolio")
                .header("Authorization", "Bearer explicit-token")
                .build()
        )
        interceptor.intercept(chain)
        assertEquals("Bearer explicit-token", chain.captured?.header("Authorization"))
    }
}
