package app.cim.family

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** How the app reaches its server (reach.kt): the order, home vs anywhere addresses,
 *  where to look for a server that moved, and the quick-pairing link. */
class ReachTest {
    @Test fun theWaysAreTriedLocalThenAddressThenIndirect() {
        assertEquals(listOf("local", "url", "indirect"), Reach.order(true, true, true))
        assertEquals(listOf("url"), Reach.order(false, true, false))
        assertEquals(emptyList<String>(), Reach.order(false, false, false))
    }

    @Test fun homeAddressesAreTellApartFromPublicOnes() {
        for (h in listOf("192.168.1.20", "10.0.0.5", "172.16.3.4", "172.31.0.1", "169.254.1.1", "127.0.0.1",
                         "nas.local", "server.lan", "box.home.arpa", "desktop", "localhost", "fd12::1", "[fe80::1]"))
            assertTrue(h, Reach.isLocalHost(h))
        for (h in listOf("photos.example.com", "8.8.8.8", "172.32.0.1", "100.64.0.1", "2001:db8::1", ""))
            assertFalse(h, Reach.isLocalHost(h))
        assertEquals("local", Reach.classify("http://192.168.1.20:8000"))
        assertEquals("url", Reach.classify("https://photos.example.com"))
    }

    @Test fun addressPartsAndSwappingTheHost() {
        assertEquals(8000, Reach.portOf("http://192.168.1.20:8000/"))
        assertEquals(443, Reach.portOf("https://photos.example.com"))
        assertEquals(80, Reach.portOf("http://nas"))
        assertEquals("http://192.168.1.77:8000", Reach.withHost("http://192.168.1.20:8000/", "192.168.1.77"))
        assertEquals("photos.example.com", Reach.hostOf("https://photos.example.com/x"))
    }

    @Test fun aMovedServerIsLookedForNearItsLastAddressFirst() {
        val hosts = Reach.subnetHosts("192.168.1.50", "192.168.1.20")
        assertEquals(253, hosts.size)                       // 1..254 without this phone
        assertFalse("192.168.1.50" in hosts)
        assertEquals("192.168.1.20", hosts[0])
        assertTrue(hosts.take(3).containsAll(listOf("192.168.1.19", "192.168.1.21")))
        assertEquals("192.168.1.1", Reach.subnetHosts("192.168.1.50")[0])
        assertEquals(emptyList<String>(), Reach.subnetHosts("100.64.3.4"))     // mobile data (CGNAT)
        assertEquals(emptyList<String>(), Reach.subnetHosts("not an ip"))
    }

    @Test fun quickPairingLinks() {
        val s = "abcdefghijklmnopqrstuvwxyz"
        val l = PairLink.parse("cimfamily://pair?s=$s&u=http://192.168.1.20:8000&u=https%3A%2F%2Fphotos.example.com%2F")!!
        assertTrue(l.quick)
        assertEquals(s, l.session)
        assertEquals(listOf("http://192.168.1.20:8000", "https://photos.example.com"), l.urls)
        assertNull(PairLink.parse("cimfamily://pair?s=$s"))                  // nowhere to go
        assertNull(PairLink.parse("cimfamily://pair?s=bad!&u=http://x"))
        assertNull(PairLink.parse("cimfamily://pair?s=$s&u=ftp://x"))
        assertNull(PairLink.parse("hello"))
        val old = PairLink.parse("cimfamily://pair?code=fs1.abc")!!
        assertFalse(old.quick)
        assertEquals("fs1.abc", old.code)
        assertEquals("fs1.xyz", PairLink.parse("fs1.xyz")!!.code)
    }
}
