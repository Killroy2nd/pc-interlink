// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink.app

import android.content.ContentResolver
import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.DocumentsContract.Document
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.system.ErrnoException
import android.system.Os
import android.system.OsConstants
import android.webkit.MimeTypeMap
import io.github.killroy2nd.pcinterlink.*
import java.io.*
import java.nio.ByteBuffer
import java.security.MessageDigest

/**
 * Files on Android are words, not paths. Without a chosen folder everything goes to Download/<name of the device>,
 * which needs no permission; a chosen folder is a tree the user opened for us.
 * Files to send: "content:..." as picked, or a copy in our own storage when the other app may take it back.
 */
class PhoneShelf(private val c: Context) : Shelf {
    private val r: ContentResolver get() = c.contentResolver
    val copies = File(c.filesDir, "outgoing").apply { mkdirs() }

    private fun why(e: Throwable): String {
        val no = generateSequence(e) { it.cause }.filterIsInstance<ErrnoException>().firstOrNull()?.errno
        val m = e.message.orEmpty()
        return when {
            no == OsConstants.ENOSPC || no == OsConstants.EDQUOT || "ENOSPC" in m || "No space" in m -> "space"
            e is SecurityException || no == OsConstants.EACCES || no == OsConstants.EROFS -> "denied"
            else -> "folder"
        }
    }
    private fun <R> plain(f: () -> R): R = try { f() } catch (e: Trouble) { throw e } catch (e: Exception) { android.util.Log.w("PCInterlink", "shelf", e); throw Trouble(why(e)) }

    private class Row(val name: String, val size: Long, val time: Long, val dir: String = "", val pending: Boolean = false)
    private fun row(u: Uri): Row? = try {
        r.query(u, null, null, null, null)?.use { q ->
            if (!q.moveToFirst()) return null
            fun text(k: String) = q.getColumnIndex(k).let { if (it < 0 || q.isNull(it)) null else q.getString(it) }
            fun num(k: String) = q.getColumnIndex(k).let { if (it < 0 || q.isNull(it)) null else q.getLong(it) }
            Row(text(OpenableColumns.DISPLAY_NAME) ?: "", num(OpenableColumns.SIZE) ?: -1, num(Document.COLUMN_LAST_MODIFIED) ?: num(MediaStore.MediaColumns.DATE_MODIFIED) ?: 0,
                text(MediaStore.MediaColumns.RELATIVE_PATH) ?: "", num(MediaStore.MediaColumns.IS_PENDING) == 1L)
        }
    } catch (_: Exception) { null }

    // ---- to send ----

    /** Something another app gave us. Kept as it is if we may come back to it later, otherwise copied. */
    fun keepFor(u: Uri, mayComeBack: Boolean): String {
        val x = row(u)
        if (mayComeBack && x != null && x.size >= 0) try {
            r.takePersistableUriPermission(u, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION); return u.toString()
        } catch (_: SecurityException) { }
        val d = File(copies, random(8).hex()).apply { mkdirs() }
        val to = File(d, Names.clean(x?.name?.ifEmpty { null } ?: u.lastPathSegment ?: "file"))
        try { (r.openInputStream(u) ?: throw Trouble("missing")).use { i -> to.outputStream().use { i.copyTo(it, 256 * 1024) } } }
        catch (e: Exception) { d.deleteRecursively(); throw if (e is IOException) Trouble(if (why(e) == "space") "space" else "unreadable") else Trouble("unreadable") }
        return to.path
    }
    /** Copies nobody waits for any more; picked files we need not remember. */
    fun tidy(outs: List<Out>) {
        val refs = outs.map { it.ref }.toSet()
        copies.listFiles()?.forEach { d -> if (d.lastModified() < System.currentTimeMillis() - 60_000 && d.listFiles().orEmpty().none { it.path in refs }) d.deleteRecursively() }
        r.persistedUriPermissions.filter { it.isReadPermission && !it.isWritePermission && it.uri.toString() !in refs && it.persistedTime < System.currentTimeMillis() - 60_000 }
            .forEach { try { r.releasePersistableUriPermission(it.uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: SecurityException) { } }
    }

    override fun look(ref: String): Look {
        if (ref.startsWith("/")) return File(ref).let { if (!it.isFile) throw Trouble("missing"); Look(it.name, it.length(), it.lastModified()) }
        val x = row(Uri.parse(ref)) ?: throw Trouble("missing")
        if (x.size < 0) throw Trouble("unreadable")
        return Look(x.name, x.size, x.time)
    }
    override fun read(ref: String): InputStream = try {
        if (ref.startsWith("/")) FileInputStream(ref) else r.openInputStream(Uri.parse(ref)) ?: throw Trouble("missing")
    } catch (e: Trouble) { throw e } catch (e: FileNotFoundException) { throw Trouble("missing") } catch (e: Exception) { throw Trouble("unreadable") }

    // ---- coming in ----

    private fun mime(name: String) = MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase()) ?: "application/octet-stream"
    private fun isMedia(u: Uri) = u.authority == MediaStore.AUTHORITY

    override fun begin(peer: Peer, id: String, name: String): String = plain {
        val tree = peer.folder
        val u = if (tree == null) r.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, name); put(MediaStore.MediaColumns.MIME_TYPE, mime(name))
            put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/" + Names.clean(peer.name)); put(MediaStore.MediaColumns.IS_PENDING, 1)
        }) else Uri.parse(tree).let { t ->
            val d = DocumentsContract.buildDocumentUriUsingTree(t, DocumentsContract.getTreeDocumentId(t))
            if (row(d) == null) throw Trouble("folder")
            DocumentsContract.createDocument(r, d, "application/octet-stream", ".pcinterlink-${peer.fp.take(8)}-$id.part")
        }
        (u ?: throw Trouble("folder")).toString()
    }

    // a newer copy of this app lies in our own storage, where no other app can change it; see Updates
    private val own by lazy { DiskShelf(Updates.dir.toPath(), Updates.dir.toPath()) }
    override fun beginApp(peer: Peer, id: String): String = plain { Updates.dir.listFiles()?.filter { it.name.endsWith(".part") }?.forEach { it.delete() }; File(Updates.dir, "$id.part").apply { createNewFile() }.path }

    override fun open(part: String): Part? {
        if (part.startsWith("/")) return own.open(part)
        val u = Uri.parse(part)
        val fd: ParcelFileDescriptor = try { r.openFileDescriptor(u, "rw") ?: return null } catch (e: FileNotFoundException) { return null } catch (e: Exception) { throw Trouble(why(e)) }
        val out = FileOutputStream(fd.fileDescriptor).channel; val read = FileInputStream(fd.fileDescriptor).channel
        out.position(out.size())
        return object : Part {
            override val size get() = out.size()
            override fun hash(into: MessageDigest) {
                val b = ByteBuffer.allocate(256 * 1024); var at = 0L
                while (at < size) { b.clear(); val n = read.read(b, at); if (n < 0) break; at += n; into.update(b.array(), 0, n) }
            }
            override fun add(b: ByteArray) = plain { val x = ByteBuffer.wrap(b); while (x.hasRemaining()) out.write(x) }
            override fun sync() = plain { out.force(true) }
            override fun close() = fd.close()
        }
    }
    /** Not every place can say it; then the writing itself will tell. */
    override fun free(part: String): Long = if (part.startsWith("/")) own.free(part) else try { r.openFileDescriptor(Uri.parse(part), "r")!!.use { f -> val s: android.system.StructStatVfs? = Os.fstatvfs(f.fileDescriptor); s?.let { it.f_bavail * it.f_frsize } ?: Long.MAX_VALUE } } catch (_: Exception) { Long.MAX_VALUE }

    /** For people: "Download/Workbench". */
    fun folderWords(folder: String?, name: String): String = if (folder == null) "Download/" + Names.clean(name) else treeWords(DocumentsContract.getTreeDocumentId(Uri.parse(folder)))
    private fun treeWords(id: String) = id.substringAfter(':').ifEmpty { if (id.startsWith("primary")) "Phone storage" else "Memory card" }
    private fun words(u: Uri, x: Row) = Placed(u.toString(), x.name, if (isMedia(u)) x.dir.trimEnd('/') else
        DocumentsContract.getDocumentId(u).substringBeforeLast('/', "").let { if (it.isEmpty()) treeWords(DocumentsContract.getTreeDocumentId(u)) else treeWords(it) })

    override fun place(part: String, name: String, about: (String) -> Unit): Placed = plain {
        if (part.startsWith("/")) { val to = Updates.file; about(to.path); to.delete(); if (!File(part).renameTo(to)) throw Trouble("folder"); return@plain Placed(to.path, name, UPDATES) }
        val u = Uri.parse(part)
        if (isMedia(u)) {
            about(part)
            // the system itself finds a free name
            if (r.update(u, ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }, null, null) != 1) throw Trouble("folder")
            words(u, row(u) ?: throw Trouble("folder"))
        } else {
            about("$part#$name")
            val to = DocumentsContract.renameDocument(r, u, name) ?: throw Trouble("folder")
            words(to, row(to) ?: throw Trouble("folder"))
        }
    }
    override fun placed(part: String, ref: String, size: Long): Placed? = if (ref.startsWith("/")) File(ref).takeIf { it.length() == size && !(part.isNotEmpty() && File(part).exists()) }?.let { Placed(ref, "PC-Interlink.apk", UPDATES) } else try {
        val u = Uri.parse(ref)
        if (isMedia(u) || part.isEmpty()) row(u)?.takeIf { !it.pending && it.size == size }?.let { words(u, it) }
        else if (row(Uri.parse(part)) != null) null
        else { // renamed just before the end: look for it
            val (doc, name) = ref.split('#', limit = 2); val d = Uri.parse(doc); val at = DocumentsContract.getDocumentId(d).substringBeforeLast('/', "")
            (1..50).firstNotNullOfOrNull { n -> val w = DocumentsContract.buildDocumentUriUsingTree(d, if (at.isEmpty()) Names.nth(name, n) else "$at/" + Names.nth(name, n)); row(w)?.takeIf { it.size == size }?.let { words(w, it) } }
        }
    } catch (_: Exception) { null }
    private val UPDATES get() = c.getString(R.string.app_name) + ", Updates"
    override fun drop(part: String) { if (part.startsWith("/")) own.drop(part) else try { Uri.parse(part).let { if (isMedia(it)) r.delete(it, null, null) else DocumentsContract.deleteDocument(r, it) } } catch (_: Exception) { } }
}
