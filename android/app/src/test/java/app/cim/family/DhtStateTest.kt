package app.cim.family

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The DHT table kept between remote links (Remote.keepState -> Dht.mergeState). */
class DhtStateTest {
    private val id = "ab".repeat(20)
    private fun node(i: Int) = "%040x".format(i) + " 1.2.3.$i 6881"
    private fun state(vararg lines: String) = (listOf(id) + lines).joinToString("\n")

    @Test fun aSessionThatReachedNothingKeepsTheSavedTable() {
        val saved = state(*(1..50).map { node(it) }.toTypedArray())
        assertEquals(saved, Dht.mergeState(saved, id))
        assertEquals(50, Dht.stateNodes(saved))
    }

    @Test fun aFewNewNodesGoFirstAndTheOldOnesStay() {
        val saved = state(*(1..50).map { node(it) }.toTypedArray())
        val m = Dht.mergeState(saved, state(node(99), node(3)))
        assertEquals(node(99), m.lines()[1])
        assertEquals(51, Dht.stateNodes(m))
    }

    @Test fun aFullFreshTableReplacesTheOld() {
        val fresh = state(*(100..140).map { node(it) }.toTypedArray())
        assertEquals(fresh, Dht.mergeState(state(node(1)), fresh))
    }

    @Test fun nearestListsSurviveAnExportImportRoundTrip() {
        val target = "cd".repeat(20)
        val s = state("n $target ${"%040x".format(7)} 1.2.3.7 6881", node(7))
        val d = Dht({ _, _ -> })
        d.importState(s)
        val out = d.exportState()
        assertTrue(out, out.lines().any { it.startsWith("n $target ") })
        assertEquals(id, out.lines()[0])
    }
}
