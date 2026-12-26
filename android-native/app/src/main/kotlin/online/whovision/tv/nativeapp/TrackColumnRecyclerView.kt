package online.whovision.tv.nativeapp

import android.content.Context
import android.util.AttributeSet
import android.view.View
import androidx.recyclerview.widget.RecyclerView

/**
 * Both columns are content-height children of the stage's sole ScrollView.
 * ScrollView can pass UNSPECIFIED with a non-zero size on newer Android:
 * RecyclerView's auto-measure then treats this as a finite viewport and
 * recycles off-screen rows, breaking links between independent columns.
 */
class TrackColumnRecyclerView @JvmOverloads constructor(
    context: Context, attrs: AttributeSet? = null, defStyleAttr: Int = 0
) : RecyclerView(context, attrs, defStyleAttr) {
    override fun onMeasure(widthSpec: Int, heightSpec: Int) {
        super.onMeasure(widthSpec, View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
    }
}
