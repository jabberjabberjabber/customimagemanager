package app.cim.family

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

/** The four words both screens show while pairing: the same as the server computes
 *  (modules/family_share/tests/test_pairing.py pins the same vector). */
class SasTest {
    private val serverPub = ByteArray(32) { it.toByte() }
    private val devicePub = ByteArray(32) { (it + 32).toByte() }

    @Test fun theSharedVector() {
        assertEquals(listOf("gift", "lock", "fish", "hammer"), Sas.words("abcdefghijklmnop", serverPub, devicePub).map { it.first })
    }

    @Test fun anotherKeyGivesOtherWords() {
        assertNotEquals(Sas.words("abcdefghijklmnop", serverPub, devicePub),
                        Sas.words("abcdefghijklmnop", serverPub, ByteArray(32) { (it + 1).toByte() }))
    }

    @Test fun sixtyFourDistinctWordsWithPictures() {
        assertEquals(64, Sas.WORDS.size)
        assertEquals(64, Sas.WORDS.map { it.first }.toSet().size)
        assertEquals(64, Sas.WORDS.map { it.second }.toSet().size)
    }
}
