package io.github.diwashleo.kurakani.bubble

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.os.SystemClock
import android.view.View
import io.github.diwashleo.kurakani.watch.safely

/** Draws the bubble: a round button with the bars of the Kurakani icon, or the sound bars of the
 * desktop HUD while it is listening and working. */
@SuppressLint("ViewConstructor")
class BubbleView(context: Context, private val levels: Levels) : View(context) {
    enum class Look(val description: String) {
        READY("Kurakani: speak"), LISTENING("Kurakani: stop and type"), WORKING("Kurakani: working");

        val width: Float get() = if (this == READY) SoundBars.HEIGHT else SoundBars.WIDTH
    }

    /** Pixels for one unit of the design, which is 34 high. */
    var unit = 1f

    var look = Look.READY
        set(value) {
            if (field == value) return
            if (value == Look.WORKING) left = levels.voice()
            field = value
            since = SystemClock.uptimeMillis()
            contentDescription = value.description
            invalidate()
        }

    private var since = 0L
    private var left: List<Double> = List(SoundBars.COUNT) { 0.0 } // the voice, once recording has ended
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val edge = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        color = SoundBars.BAR
        alpha = 60 // so that it can be seen on a dark app
    }

    init {
        contentDescription = look.description
        isClickable = true
    }

    override fun onDraw(canvas: Canvas) = safely("drawing the bubble") { draw(canvas, unit) }

    private fun draw(canvas: Canvas, unit: Float) {
        canvas.scale(unit, unit)
        val width = look.width
        val height = SoundBars.HEIGHT
        fill.color = SoundBars.BACKGROUND
        fill.alpha = (255 * SoundBars.OPACITY).toInt()
        canvas.drawRoundRect(0f, 0f, width, height, height / 2, height / 2, fill)
        edge.strokeWidth = 0.8f
        canvas.drawRoundRect(0.4f, 0.4f, width - 0.4f, height - 0.4f, height / 2, height / 2, edge)
        if (look == Look.READY) {
            drawIcon(canvas)
            return
        }
        val seconds = (SystemClock.uptimeMillis() - since) / 1000.0
        val listening = look == Look.LISTENING
        val reaches = if (listening) levels.voice() else SoundBars.settle(left, seconds)
        for (bar in SoundBars.bars(reaches, listening)) {
            fill.color = bar.color
            val half = (bar.width / 2).toFloat()
            val x = bar.x.toFloat()
            canvas.drawRoundRect(x - half, bar.top.toFloat(), x + half, bar.bottom.toFloat(), half, half, fill)
        }
        if (isAttachedToWindow) postInvalidateDelayed(SoundBars.FRAME_MS)
    }

    private fun drawIcon(canvas: Canvas) {
        fill.color = SoundBars.BAR
        val middle = SoundBars.HEIGHT / 2
        ICON.forEachIndexed { i, share ->
            val x = middle + (i - 1.5f) * 4.6f
            val half = share * SoundBars.HEIGHT * 0.31f
            canvas.drawRoundRect(x - 1.4f, middle - half, x + 1.4f, middle + half, 1.4f, 1.4f, fill)
        }
    }

    private companion object {
        val ICON = floatArrayOf(0.38f, 0.75f, 0.5f, 0.25f)
    }
}
