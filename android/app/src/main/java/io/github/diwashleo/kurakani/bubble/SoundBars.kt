package io.github.diwashleo.kurakani.bubble

import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin

/** The small sound wave of the desktop HUD, with the same sizes, colours and movements:
 * kurakani/hud_geometry.py. Lengths are in dp before scaling, with y pointing down. */
object SoundBars {
    const val WIDTH = 108f
    const val HEIGHT = 34f
    private const val MIDDLE = 17.0

    const val BACKGROUND = 0xFF17181C.toInt()
    const val BAR = 0xFFF5F3EF.toInt()
    const val NEWEST_BAR = 0xFFFF5A4F.toInt() // only while listening
    const val OPACITY = 0.9f

    const val FRAME_MS = 33L
    private const val SETTLE = 0.25 // seconds, from the voice to the ripple

    const val COUNT = 19
    private const val NEWEST = 2
    private const val BAR_WIDTH = 2.2
    private const val SPACING = 4.7
    private const val MAX_REACH = 10.5

    // Speech at this RMS or louder reaches the full height. The exponent lifts normal speech.
    private const val FULL_SCALE = 0.06
    private const val EXPONENT = 0.7
    const val SAMPLES_PER_BAR = 5 // of 10 ms each

    class Bar(val x: Double, val top: Double, val bottom: Double, val width: Double, val color: Int)

    fun loudness(rms: Double): Double = min(1.0, (max(0.0, rms) / FULL_SCALE).pow(EXPONENT))

    /** The reach of every bar, newest on the right. Only complete bars are shown, so a bar
     * never changes while it moves left. Each sample is (running count, rms). */
    fun voice(samples: List<Pair<Long, Float>>): List<Double> {
        val groups = samples.groupBy({ it.first / SAMPLES_PER_BAR }, { it.second.toDouble() })
        val end = (samples.lastOrNull()?.let { it.first + 1 } ?: 0) / SAMPLES_PER_BAR
        return (end - COUNT until end).map { number ->
            groups[number]?.let { loudness(it.sum() / it.size) * MAX_REACH } ?: 0.0
        }
    }

    /** While processing: dots with a travelling wave. */
    fun ripple(seconds: Double): List<Double> = List(COUNT) { 1 + 3.4 * max(0.0, sin(5 * seconds - 0.5 * it)) }

    /** The ripple, reached smoothly from the bars the voice left behind. */
    fun settle(start: List<Double>, seconds: Double): List<Double> {
        val t = 1 - (1 - min(1.0, seconds / SETTLE)).pow(3)
        return start.zip(ripple(seconds)) { a, b -> a + (b - a) * t }
    }

    fun bars(reaches: List<Double>, listening: Boolean): List<Bar> {
        val left = WIDTH / 2 - (COUNT - 1) * SPACING / 2
        val firstNew = if (listening) COUNT - NEWEST else COUNT
        return reaches.mapIndexed { i, reach ->
            Bar(
                left + i * SPACING, MIDDLE - reach - BAR_WIDTH / 2, MIDDLE + reach + BAR_WIDTH / 2, BAR_WIDTH,
                if (i >= firstNew) NEWEST_BAR else BAR,
            )
        }
    }
}

/** The loudness of the last seconds. The microphone writes it, the screen reads it. */
class Levels {
    private val samples = ArrayDeque<Pair<Long, Float>>()
    private var count = 0L

    @Synchronized
    fun add(rms: Float) {
        samples.addLast(count++ to rms)
        if (samples.size > SoundBars.SAMPLES_PER_BAR * (SoundBars.COUNT + 2)) samples.removeFirst()
    }

    @Synchronized
    fun clear() = samples.clear()

    @Synchronized
    fun voice(): List<Double> = SoundBars.voice(samples.toList())
}
