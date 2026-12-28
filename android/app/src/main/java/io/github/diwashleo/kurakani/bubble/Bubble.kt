package io.github.diwashleo.kurakani.bubble

import android.annotation.SuppressLint
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.widget.TextView
import io.github.diwashleo.kurakani.audio.Dictation
import io.github.diwashleo.kurakani.audio.Message
import io.github.diwashleo.kurakani.kurakani
import io.github.diwashleo.kurakani.ui.MainActivity
import io.github.diwashleo.kurakani.watch.Diary
import io.github.diwashleo.kurakani.watch.safely
import java.util.concurrent.Executors
import kotlin.math.hypot
import kotlin.math.roundToInt

/**
 * The floating bubble. Tap to start and to stop, or hold it while speaking. It can be dragged to
 * another place, and stays there above the keyboard. Only for the main thread.
 */
class Bubble(private val service: KurakaniService) : Dictation.Client {
    private val app = service.kurakani
    private val dictation = app.dictation
    private val windows = service.getSystemService(WindowManager::class.java)
    private val main = Handler(Looper.getMainLooper())
    private val typing = Executors.newSingleThreadExecutor()
    private val inserter = Inserter(service)

    /** Only one for the whole time, so that opening and closing the keyboard costs nothing. */
    private var view: BubbleView? = null
    private var shown = false
    private var closed = false
    private val place = overlay()
    private var message: View? = null
    private val hideMessage = Runnable(::removeMessage)

    private var keyboardTop = 0
    private var wanted = false // the keyboard is open in a text field
    private var target = "" // the app with the field, now
    private var startedIn = "" // and when the user began to speak
    private var typingNow = false

    /** Whether the bubble is busy with a dictation that was started here. */
    private val mine: Boolean get() = typingNow || dictation.owner === this

    // --- Shown and hidden by the service

    fun show(keyboardTop: Int, app: String) {
        this.keyboardTop = keyboardTop
        target = app
        wanted = true
        if (!closed && !dragging) update()
    }

    fun hide() {
        if (!wanted && !mine) return remove()
        wanted = false
        if (mine && dictation.state.value == Dictation.State.LISTENING) dictation.finish() // nothing gets lost
        if (!mine) remove()
    }

    fun close() {
        closed = true
        if (mine) dictation.cancel()
        wanted = false
        remove()
        removeMessage()
        typing.shutdown()
    }

    private fun remove() {
        main.removeCallbacks(held)
        if (shown) view?.let(::takeAway)
        shown = false
        pressed = false
        holding = false
        dragging = false
    }

    /** At once, so that the same view can come back at once. */
    private fun takeAway(view: View) {
        try {
            windows.removeViewImmediate(view)
        } catch (_: IllegalArgumentException) {
            // Android has already done it.
        }
    }

    // --- Look and place

    private fun look(): BubbleView.Look = when {
        !mine || (pressed && !holding) -> BubbleView.Look.READY // a press may still become a drag
        dictation.state.value == Dictation.State.LISTENING -> BubbleView.Look.LISTENING
        else -> BubbleView.Look.WORKING
    }

    private fun update() {
        if (closed || !(wanted || shown)) return
        val view = view ?: BubbleView(service, dictation.levels).also {
            listenToTouch(it)
            view = it
        }
        val screen = Screen.of(service)
        val settings = app.settings.now
        view.unit = screen.density * SCALE * settings.bubbleSize
        view.look = look()
        val before = listOf(place.x, place.y, place.width, place.height)
        val across = settings.bubbleAcross.takeIf { it.isFinite() } ?: 1f
        val above = settings.bubbleAbove.takeIf { it.isFinite() } ?: 72f
        place.width = (view.look.width * view.unit).roundToInt()
        place.height = (SoundBars.HEIGHT * view.unit).roundToInt()
        // The round button decides the place, and the wider one grows away from the edge.
        val small = SoundBars.HEIGHT * view.unit
        val margin = MARGIN * screen.density
        val left = margin + across * (screen.width - small - 2 * margin)
        val x = if (across > 0.5f) left + small - place.width else left
        place.x = x.roundToInt().coerceIn(0, maxOf(0, screen.width - place.width))
        val y = keyboardTop - above * screen.density - place.height
        place.y = y.roundToInt().coerceIn((40 * screen.density).toInt(), maxOf((40 * screen.density).toInt(), keyboardTop - place.height))
        try {
            if (!shown) {
                windows.addView(view, place)
                shown = true
            } else if (before != listOf(place.x, place.y, place.width, place.height)) {
                windows.updateViewLayout(view, place)
            }
        } catch (error: RuntimeException) { // the permission was taken away, or Android has removed it
            Diary.error("showing the bubble", error)
            takeAway(view)
            shown = false
            this.view = null
        }
        view.invalidate()
    }

    // --- Touch

    private var pressed = false
    private var holding = false
    private var dragging = false
    private var downX = 0f
    private var downY = 0f
    private var fromX = 0
    private var fromY = 0
    private val held = Runnable {
        safely("holding the bubble") {
            if (pressed && mine && !dragging) {
                holding = true
                view?.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                update()
            }
        }
    }

    @SuppressLint("ClickableViewAccessibility") // a tap also calls performClick()
    private fun listenToTouch(view: BubbleView) {
        val slop = ViewConfiguration.get(service).scaledTouchSlop
        view.setOnClickListener { safely("a tap") { toggle() } } // for TalkBack
        view.setOnTouchListener { _, event ->
            safely("a touch") { touched(view, event, slop) }
            true
        }
    }

    private fun touched(view: BubbleView, event: MotionEvent, slop: Int) {
        when (event.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downX = event.rawX
                downY = event.rawY
                fromX = place.x
                fromY = place.y
                if (mine) {
                    toggle() // stops at once
                } else {
                    pressed = true
                    holding = false
                    // Already listens now, so that the first word is not cut off.
                    start()
                    main.postDelayed(held, HOLD_MS)
                }
            }
            MotionEvent.ACTION_MOVE -> if (pressed && !holding) {
                val x = event.rawX - downX
                val y = event.rawY - downY
                if (!dragging && hypot(x, y) > slop) {
                    dragging = true
                    main.removeCallbacks(held)
                    if (mine) dictation.cancel()
                }
                if (dragging) drag(x, y)
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> if (pressed) {
                main.removeCallbacks(held)
                pressed = false
                val wasHeld = holding
                holding = false
                when {
                    dragging -> {
                        dragging = false
                        savePlace()
                    }
                    wasHeld -> if (mine) dictation.finish()
                    else -> view.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                }
                update()
            }
        }
    }

    private fun toggle() {
        if (!mine) {
            start()
        } else if (dictation.state.value == Dictation.State.LISTENING) {
            dictation.finish()
            view?.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
        }
        update()
    }

    private fun start() {
        if (typingNow) return
        removeMessage()
        startedIn = target
        dictation.start(this)
    }

    private fun drag(x: Float, y: Float) {
        val screen = Screen.of(service)
        place.x = (fromX + x).roundToInt().coerceIn(0, maxOf(0, screen.width - place.width))
        place.y = (fromY + y).roundToInt().coerceIn(0, maxOf(0, keyboardTop - place.height))
        view?.let { runCatching { windows.updateViewLayout(it, place) } }
    }

    private fun savePlace() {
        val screen = Screen.of(service)
        val margin = MARGIN * screen.density
        val across = (place.x - margin) / (screen.width - place.width - 2 * margin)
        val above = (keyboardTop - place.y - place.height) / screen.density
        if (!across.isFinite() || !above.isFinite()) return
        app.settings.change { it.copy(bubbleAcross = across.coerceIn(0f, 1f), bubbleAbove = above.coerceAtLeast(0f)) }
    }

    // --- Results

    override fun onText(text: String) {
        if (closed) return inserter.copy(text) // the service has stopped in the meantime, but nothing gets lost
        typingNow = true
        typing.execute {
            var result = Inserter.Result.COPIED
            safely("typing") { result = inserter.insert(text, startedIn) }
            Diary.add("The text was ${result.name.lowercase()}")
            main.post {
                typingNow = false
                safely("after typing") {
                    done()
                    if (result == Inserter.Result.COPIED) {
                        onMessage(Message("Kurakani could not type here. The text is copied: hold a text field and choose Paste."))
                    }
                }
            }
        }
    }

    override fun onMessage(message: Message) {
        if (!typingNow && dictation.state.value == Dictation.State.IDLE) done()
        showMessage(message)
    }

    private fun done() {
        if (wanted) update() else remove()
    }

    // --- Messages

    private fun showMessage(message: Message) {
        removeMessage()
        if (closed) return
        val screen = Screen.of(service)
        val space = (14 * screen.density).toInt()
        val view = TextView(service).apply {
            text = message.page?.let { "${message.text} Tap here to open ${it.title}." } ?: message.text
            setTextColor(SoundBars.BAR)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
            setPadding(space, space * 3 / 4, space, space * 3 / 4)
            maxWidth = minOf((300 * screen.density).toInt(), screen.width - 2 * space)
            background = GradientDrawable().apply {
                setColor(SoundBars.BACKGROUND)
                cornerRadius = 14 * screen.density
                setStroke(screen.density.roundToInt(), 0x3CF5F3EF)
            }
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            setOnClickListener {
                safely("opening the app") {
                    removeMessage()
                    message.page?.let { page -> service.startActivity(MainActivity.open(service, page)) }
                }
            }
        }
        view.measure(View.MeasureSpec.UNSPECIFIED, View.MeasureSpec.UNSPECIFIED)
        val where = overlay().apply {
            width = WindowManager.LayoutParams.WRAP_CONTENT
            height = WindowManager.LayoutParams.WRAP_CONTENT
            x = (screen.width - view.measuredWidth) / 2
            y = maxOf((40 * screen.density).toInt(), place.y - view.measuredHeight - space)
        }
        if (runCatching { windows.addView(view, where) }.isSuccess) {
            this.message = view
            main.postDelayed(hideMessage, MESSAGE_MS)
        }
    }

    private fun removeMessage() {
        main.removeCallbacks(hideMessage)
        message?.let(::takeAway)
        message = null
    }

    private fun overlay() = WindowManager.LayoutParams(
        WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
        // Never takes the focus from the field, and lets touches next to it through.
        WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
        PixelFormat.TRANSLUCENT,
    ).apply {
        gravity = Gravity.TOP or Gravity.LEFT
        title = "Kurakani"
        layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
        if (android.os.Build.VERSION.SDK_INT >= 30) fitInsetsTypes = 0
    }

    companion object {
        const val SCALE = 1.35f // makes the bars of the HUD large enough for a finger
        private const val MARGIN = 8f
        private const val HOLD_MS = 300L
        private const val MESSAGE_MS = 7000L
    }
}
