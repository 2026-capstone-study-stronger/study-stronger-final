package com.example.study_stronger

import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.core.content.IntentCompat
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.concurrent.Executors

class MainActivity : FlutterActivity() {
    private val pdfReader = Executors.newSingleThreadExecutor()
    private var receiver: EventChannel.EventSink? = null
    private var pending: Result<Map<String, Any>>? = null
    private var shareVersion = 0

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState == null) receivePdf(intent)
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        EventChannel(flutterEngine.dartExecutor.binaryMessenger, "study_stronger/shared_pdf")
            .setStreamHandler(object : EventChannel.StreamHandler {
                override fun onListen(arguments: Any?, events: EventChannel.EventSink) {
                    receiver = events
                    deliver()
                }

                override fun onCancel(arguments: Any?) {
                    receiver = null
                }
            })
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        receivePdf(intent)
    }

    private fun receivePdf(intent: Intent?) {
        if (intent == null || intent.type != "application/pdf" ||
            (intent.action != Intent.ACTION_SEND && intent.action != Intent.ACTION_SEND_MULTIPLE)) return
        val version = ++shareVersion
        pending = null
        val uri = runCatching {
            val stream = if (intent.action == Intent.ACTION_SEND_MULTIPLE) {
                IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
                    ?.let { if (it.size == 1) it.single() else throw IOException("Expected one PDF") }
            } else {
                IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java)
            }
            stream ?: intent.clipData?.takeIf { it.itemCount == 1 }?.getItemAt(0)?.uri
        }.getOrNull()
        pdfReader.execute {
            val result = runCatching {
                if (uri == null || uri.scheme != "content") throw IOException("Missing PDF content URI")
                val name = readPdfName(uri)
                val bytes = contentResolver.openInputStream(uri)?.use { input ->
                    val output = ByteArrayOutputStream()
                    val buffer = ByteArray(8192)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        if (output.size() + count > 10 * 1024 * 1024) {
                            throw IOException("PDF exceeds upload limit")
                        }
                        output.write(buffer, 0, count)
                    }
                    output.toByteArray()
                } ?: throw IOException("PDF unavailable")
                val signature = "%PDF-".toByteArray(Charsets.US_ASCII)
                if (bytes.size < signature.size || !bytes.copyOf(signature.size).contentEquals(signature)) {
                    throw IOException("Invalid PDF signature")
                }
                mapOf("name" to name, "bytes" to bytes)
            }
            runOnUiThread {
                if (version == shareVersion && !isDestroyed) {
                    pending = result
                    deliver()
                }
            }
        }
    }

    private fun readPdfName(uri: Uri): String {
        val displayName = runCatching {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                ?.use { cursor -> if (cursor.moveToFirst()) cursor.getString(0) else null }
        }.getOrNull()
        val name = displayName.orEmpty().substringAfterLast('/').substringAfterLast('\\')
            .filterNot { it.isISOControl() }
            .trim()
        return if (name.endsWith(".pdf", ignoreCase = true) && name.length in 5..180) {
            name
        } else {
            "공유한 노트.pdf"
        }
    }

    private fun deliver() {
        val sink = receiver ?: return
        val result = pending ?: return
        pending = null
        result.fold({ sink.success(it) }, { sink.error("invalid_pdf", null, null) })
    }

    override fun onDestroy() {
        pdfReader.shutdownNow()
        super.onDestroy()
    }
}
