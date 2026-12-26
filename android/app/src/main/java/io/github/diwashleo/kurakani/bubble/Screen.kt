package io.github.diwashleo.kurakani.bubble

import android.content.Context
import android.hardware.display.DisplayManager
import android.util.DisplayMetrics
import android.view.Display

class Screen(val width: Int, val height: Int, val density: Float) {
    companion object {
        /** The whole screen, as it is turned now. */
        @Suppress("DEPRECATION") // the replacement needs the context of a window
        fun of(context: Context): Screen {
            val display = context.getSystemService(DisplayManager::class.java).getDisplay(Display.DEFAULT_DISPLAY)
            val metrics = DisplayMetrics().also(display::getRealMetrics)
            return Screen(metrics.widthPixels, metrics.heightPixels, metrics.density)
        }
    }
}
