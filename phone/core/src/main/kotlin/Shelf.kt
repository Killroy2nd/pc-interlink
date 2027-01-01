// SPDX-License-Identifier: GPL-3.0-or-later
package io.github.killroy2nd.pcinterlink

import java.io.Closeable
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.channels.FileChannel
import java.nio.file.*
import java.nio.file.StandardOpenOption.*
import java.nio.file.attribute.BasicFileAttributes
import java.security.MessageDigest

/** Why a file cannot be taken or read, in a word of the protocol. */
class Trouble(val why: String) : IOException(why)

class Look(val name: String, val size: Long, val mtime: Long)
class Placed(val ref: String, val name: String, /** for people: "Download/Workbench" */ val where: String)

/** A file that is still coming. Written only at its end. */
interface Part : Closeable {
    val size: Long
    fun hash(into: MessageDigest)
    fun add(b: ByteArray)
    fun sync()
}

/** Where files live. On Android folders are not paths, therefore this border. Everything may throw [Trouble]. */
interface Shelf {
    fun look(ref: String): Look
    fun read(ref: String): InputStream
    /** Room for a new file from this device; gives back the word under which [open] finds it again. */
    fun begin(peer: Peer, id: String, name: String): String
    /** The same for a newer copy of this very app: apart from all other files. null: it is a file like any other. */
    fun beginApp(peer: Peer, id: String): String? = null
    /** null: it is not there any more. */
    fun open(part: String): Part?
    fun free(part: String): Long
    /** Gives the finished file its name, never over another one. [about] is called with the final ref before it happens. */
    fun place(part: String, name: String, about: (String) -> Unit): Placed
    /** After a crash: had [place] come to its end? */
    fun placed(part: String, ref: String, size: Long): Placed?
    fun drop(part: String)
}

fun MessageDigest.feed(s: InputStream, max: Long) {
    val b = ByteArray(256 * 1024); var left = max
    while (left > 0) {
        val n = s.read(b, 0, minOf(left, b.size.toLong()).toInt())
        if (n < 0) throw java.io.EOFException()
        update(b, 0, n); left -= n
    }
}

/** Ordinary folders: for the tests, and for the app's own storage. */
class DiskShelf(private val downloads: Path, private val home: Path) : Shelf {
    private fun <R> plain(f: () -> R): R = try { f() } catch (e: Trouble) { throw e } catch (e: IOException) {
        val m = e.message ?: ""
        throw Trouble(when {
            "No space" in m || "quota" in m -> "space"
            e is AccessDeniedException || "Read-only" in m || "Permission" in m -> "denied"
            else -> "folder"
        })
    } catch (_: SecurityException) { throw Trouble("denied") }

    override fun look(ref: String): Look {
        val p = Path.of(ref)
        val a = try { Files.readAttributes(p, BasicFileAttributes::class.java) } catch (e: AccessDeniedException) { throw Trouble("unreadable") } catch (e: IOException) { throw Trouble("missing") }
        if (!a.isRegularFile) throw Trouble("missing")
        val t = a.lastModifiedTime().toInstant()
        return Look(p.fileName.toString(), a.size(), t.epochSecond * 1_000_000_000 + t.nano)
    }
    override fun read(ref: String): InputStream = try { Files.newInputStream(Path.of(ref)) } catch (e: IOException) { throw Trouble("missing") }

    override fun begin(peer: Peer, id: String, name: String) = plain {
        // a chosen folder is never made again: its card may be taken out
        val d = peer.folder?.let(Path::of) ?: Files.createDirectories(downloads.resolve(Names.clean(peer.name)))
        if (!Files.isDirectory(d)) throw Trouble("folder")
        val p = d.resolve(".pcinterlink-${peer.fp.take(8)}-$id.part")
        Files.deleteIfExists(p)
        Files.newByteChannel(p, CREATE_NEW, WRITE).close()
        p.toString()
    }

    override fun open(part: String): Part? {
        val c = try { FileChannel.open(Path.of(part), READ, WRITE, LinkOption.NOFOLLOW_LINKS) } catch (e: NoSuchFileException) { return null } catch (e: IOException) { return plain { throw e } }
        c.position(c.size())
        return object : Part {
            override val size get() = c.size()
            override fun hash(into: MessageDigest) {
                val b = ByteBuffer.allocate(256 * 1024); var at = 0L
                while (at < c.size()) { b.clear(); val n = c.read(b, at); if (n < 0) break; at += n; into.update(b.array(), 0, n) }
            }
            override fun add(b: ByteArray) = plain { val x = ByteBuffer.wrap(b); while (x.hasRemaining()) c.write(x) }
            override fun sync() = plain { c.force(true) }
            override fun close() = c.close()
        }
    }
    /** Android answers Files.getFileStore with a SecurityException, always. No answer at all: then the writing itself will tell. */
    override fun free(part: String) = (java.io.File(part).parentFile ?: throw Trouble("folder")).let { if (it.totalSpace == 0L) Long.MAX_VALUE else it.usableSpace }

    private fun words(p: Path): Placed {
        val d = p.parent
        return Placed(p.toString(), p.fileName.toString(), if (d.startsWith(home)) home.relativize(d).toString() else d.subpath(maxOf(0, d.nameCount - 2), d.nameCount).toString())
    }
    override fun place(part: String, name: String, about: (String) -> Unit): Placed = plain {
        val p = Path.of(part)
        while (true) {
            val to = generateSequence(1) { it + 1 }.map { p.resolveSibling(Names.nth(name, it)) }.first { !Files.exists(it, LinkOption.NOFOLLOW_LINKS) }
            about(to.toString())
            // a hard link fails if something is there; without links an empty file reserves the name
            try {
                try { Files.createLink(to, p); Files.delete(p) } catch (e: FileAlreadyExistsException) { throw e } catch (e: Exception) {
                    if (e !is IOException && e !is UnsupportedOperationException) throw e
                    Files.newByteChannel(to, CREATE_NEW, WRITE).close()
                    Files.move(p, to, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE)
                }
            } catch (e: FileAlreadyExistsException) { continue }
            return@plain words(to)
        }
        @Suppress("UNREACHABLE_CODE") error("")
    }
    override fun placed(part: String, ref: String, size: Long): Placed? {
        val p = Path.of(part); val to = Path.of(ref)
        if (!Files.isRegularFile(to, LinkOption.NOFOLLOW_LINKS)) return null
        if (!Files.exists(p, LinkOption.NOFOLLOW_LINKS)) return if (Files.size(to) == size) words(to) else null
        if (Files.isSameFile(p, to)) { Files.delete(p); return words(to) }
        if (Files.size(to) == 0L && size > 0) Files.delete(to) // our empty place holder
        return null
    }
    override fun drop(part: String) { try { Files.deleteIfExists(Path.of(part)) } catch (_: IOException) { } }
}
