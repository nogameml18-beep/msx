package online.whovision.tv.nativeapp

import android.content.Context
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.TextView
import androidx.recyclerview.widget.DiffUtil
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView

/**
 * Two independently keyed columns in the existing immersive modal.
 * The Activity keeps the window, Back, PiP and the verified alternate-source
 * controls; these adapters only render current Media3 track state.
 */
class AudioSubtitleDialog(context: Context, private val tv: Boolean, private val rowsChanged: Runnable) {
    data class Row(val key: Any, val title: String, val selected: Boolean, val enabled: Boolean,
                   val action: Runnable)

    val view: View = LayoutInflater.from(context).inflate(R.layout.native_audio_subtitle_columns, null, false)
    private val audio: RecyclerView = view.findViewById(R.id.track_audio_rows)
    private val text: RecyclerView = view.findViewById(R.id.track_subtitle_rows)
    private val audioStatus: TextView = view.findViewById(R.id.track_audio_status)
    private val textStatus: TextView = view.findViewById(R.id.track_subtitle_status)
    private val audioRows = TrackAdapter(true)
    private val textRows = TrackAdapter(false)
    private var pendingChanged = false
    private var preferredFocusKey: Any? = null
    private var preferredFocusWasAudio = true
    val rowCount: Int get() = audioRows.itemCount + textRows.itemCount

    init {
        for ((list, adapter) in listOf(audio to audioRows, text to textRows)) {
            // The surrounding modal owns vertical scrolling. An internal RecyclerView
            // scroll would recycle "Desligadas" and disconnect D-pad neighbours.
            list.layoutManager = object : LinearLayoutManager(context, RecyclerView.VERTICAL, false) {
                override fun canScrollVertically() = false
            }
            list.setHasFixedSize(false)
            list.isNestedScrollingEnabled = false // the original outer scroll also holds authorized source versions
            list.itemAnimator = null
            list.adapter = adapter
            list.addOnChildAttachStateChangeListener(object : RecyclerView.OnChildAttachStateChangeListener {
                override fun onChildViewAttachedToWindow(view: View) { signalChanged() }
                override fun onChildViewDetachedFromWindow(view: View) { signalChanged() }
            })
        }
        if (tv) {
            view.findViewById<TextView>(R.id.track_audio_heading).textSize = 19f
            view.findViewById<TextView>(R.id.track_subtitle_heading).textSize = 19f
            audioStatus.textSize = 15f
            textStatus.textSize = 15f
        }
    }

    fun update(audioItems: List<Row>, textItems: List<Row>, audioHint: String, textHint: String) {
        val focus = view.findFocus()
        val wasAudio = belongs(audio, focus)
        val focusRow = if (wasAudio) audioRows.rowForView(focus) else textRows.rowForView(focus)
        val changed = audioRows.submit(audioItems) or textRows.submit(textItems)
        status(audioStatus, audioHint)
        status(textStatus, textHint)
        // Selection-only updates do not remove/rebuild the existing view or shift focus.
        if (changed && focusRow != null) {
            preferredFocusKey = focusRow.key
            preferredFocusWasAudio = wasAudio
        }
        if (changed) signalChanged()
    }

    private fun status(view: TextView, hint: String) {
        view.text = hint
        view.visibility = if (hint.isEmpty()) View.GONE else View.VISIBLE
    }

    private fun signalChanged() {
        if (pendingChanged) return
        pendingChanged = true
        view.post {
            pendingChanged = false
            rowsChanged.run()
            restoreStructuralFocus()
        }
    }

    private fun restoreStructuralFocus() {
        val key = preferredFocusKey ?: return
        val adapter = if (preferredFocusWasAudio) audioRows else textRows
        val list = if (preferredFocusWasAudio) audio else text
        val position = adapter.items.indexOfFirst { it.key == key && it.enabled }
        if (position >= 0) {
            val button = list.findViewHolderForAdapterPosition(position)?.itemView
            if (button != null) {
                preferredFocusKey = null
                button.isFocusableInTouchMode = true
                button.requestFocus()
            } else list.scrollToPosition(position)
        } else {
            preferredFocusKey = null
            preferredButton()?.requestFocus()
        }
    }

    fun preferredButton(): Button? {
        fun selected(list: RecyclerView, adapter: TrackAdapter): Button? {
            val chosen = adapter.items.indexOfFirst { it.selected && it.enabled }
            return buttonAt(list, if (chosen >= 0) chosen else adapter.items.indexOfFirst { it.enabled })
        }
        return selected(audio, audioRows) ?: selected(text, textRows)
    }

    private fun belongs(list: RecyclerView, candidate: View?): Boolean {
        var child: View? = candidate
        while (child != null) {
            if (child === list) return true
            child = child.parent as? View
        }
        return false
    }

    private fun buttonAt(list: RecyclerView, position: Int): Button? =
        if (position < 0) null else list.findViewHolderForAdapterPosition(position)?.itemView as? Button

    private fun enabledPositions(adapter: TrackAdapter): List<Int> =
        adapter.items.indices.filter { adapter.items[it].enabled }

    /** Deterministic focus mapping by position, independent of duplicated labels. */
    fun linkFocus(after: Button) {
        val a = enabledPositions(audioRows)
        val t = enabledPositions(textRows)
        fun link(list: RecyclerView, positions: List<Int>, other: RecyclerView, opposite: List<Int>, left: Boolean) {
            positions.forEachIndexed { ordinal, pos ->
                val b = buttonAt(list, pos) ?: return@forEachIndexed
                b.nextFocusUpId = buttonAt(list, positions.getOrNull(ordinal - 1) ?: pos)?.id ?: b.id
                b.nextFocusDownId = buttonAt(list, positions.getOrNull(ordinal + 1) ?: -1)?.id ?: after.id
                val peer = if (opposite.isEmpty()) after else buttonAt(other, opposite[minOf(ordinal, opposite.lastIndex)]) ?: after
                if (left) { b.nextFocusLeftId = b.id; b.nextFocusRightId = peer.id }
                else { b.nextFocusLeftId = peer.id; b.nextFocusRightId = b.id }
            }
        }
        link(audio, a, text, t, true)
        link(text, t, audio, a, false)
        after.nextFocusUpId = (buttonAt(audio, a.lastOrNull() ?: -1) ?: buttonAt(text, t.lastOrNull() ?: -1))?.id ?: after.id
    }

    fun contains(candidate: View?): Boolean = belongs(audio, candidate) || belongs(text, candidate)

    private inner class TrackAdapter(private val isAudio: Boolean) : RecyclerView.Adapter<TrackHolder>() {
        var items: List<Row> = emptyList()
            private set
        private val ids = HashMap<Any, Long>()
        private var nextId = 1L

        init { setHasStableIds(true) }
        override fun getItemId(position: Int): Long = ids.getOrPut(items[position].key) { nextId++ }
        override fun getItemCount() = items.size
        override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): TrackHolder {
            val button = LayoutInflater.from(parent.context).inflate(R.layout.native_media_track_row, parent, false) as Button
            button.id = View.generateViewId()
            if (tv) button.textSize = 16f
            return TrackHolder(button)
        }
        override fun onBindViewHolder(holder: TrackHolder, position: Int) {
            val row = items[position]
            val b = holder.button
            b.text = row.title + if (row.selected) "  ✓" else ""
            b.contentDescription = (if (isAudio) "Áudio: " else "Legendas: ") + row.title +
                (if (row.selected) " · selecionada" else "") + (if (row.enabled) "" else " · incompatível")
            b.isSelected = row.selected
            b.isEnabled = row.enabled
            b.isFocusable = row.enabled
            b.alpha = if (row.enabled) 1f else .55f
            b.setOnClickListener {
                val p = holder.bindingAdapterPosition
                if (p != RecyclerView.NO_POSITION && items[p].enabled) {
                    b.isFocusableInTouchMode = true
                    b.requestFocus()
                    items[p].action.run()
                }
            }
        }
        fun rowForView(v: View?): Row? {
            if (v == null) return null
            val list = if (isAudio) audio else text
            val holder = list.findContainingViewHolder(v) ?: return null
            return items.getOrNull(holder.bindingAdapterPosition)
        }
        private fun samePresentation(a: Row, b: Row) =
            a.title == b.title && a.selected == b.selected && a.enabled == b.enabled

        fun submit(rows: List<Row>): Boolean {
            val previous = items
            val structureChanged = previous.map { it.key } != rows.map { it.key }
            items = rows.toList()
            if (!structureChanged) {
                for (index in rows.indices)
                    if (!samePresentation(previous[index], rows[index])) notifyItemChanged(index, "selection")
            } else {
                DiffUtil.calculateDiff(object : DiffUtil.Callback() {
                    override fun getOldListSize() = previous.size
                    override fun getNewListSize() = rows.size
                    override fun areItemsTheSame(oldItemPosition: Int, newItemPosition: Int) =
                        previous[oldItemPosition].key == rows[newItemPosition].key
                    override fun areContentsTheSame(oldItemPosition: Int, newItemPosition: Int) =
                        samePresentation(previous[oldItemPosition], rows[newItemPosition])
                }, false).dispatchUpdatesTo(this)
            }
            return structureChanged
        }
    }

    private class TrackHolder(val button: Button) : RecyclerView.ViewHolder(button)
}
