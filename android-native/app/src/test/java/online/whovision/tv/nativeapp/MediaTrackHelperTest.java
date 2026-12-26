package online.whovision.tv.nativeapp;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.TrackGroup;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.TrackSelectionParameters;
import androidx.media3.common.Tracks;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import java.util.Arrays;
import java.util.List;
import static org.junit.Assert.*;

// Android-dependent Media3 objects must not be constructed against mockable android.jar.
@RunWith(RobolectricTestRunner.class)
@Config(sdk=28,manifest=Config.NONE)
public class MediaTrackHelperTest {
    private static Tracks.Group group(String id, boolean selected, boolean supported, Format... formats){
        int[] support=new int[formats.length];boolean[] selection=new boolean[formats.length];
        Arrays.fill(support,supported?C.FORMAT_HANDLED:C.FORMAT_UNSUPPORTED_SUBTYPE);
        selection[0]=selected;
        return new Tracks.Group(new TrackGroup(id,formats),false,support,selection);
    }
    private static Format audio(String id){return new Format.Builder().setId(id).setLanguage("pt-BR")
        .setSampleMimeType(MimeTypes.AUDIO_AAC).setChannelCount(2).build();}
    private static Format text(String id){return new Format.Builder().setId(id).setLanguage("en")
        .setSampleMimeType(MimeTypes.TEXT_VTT).build();}
    @Test public void sameLanguageTracksHaveDifferentRealKeysAndStableSelection(){
        Tracks.Group first=group("a",true,true,audio("a"));
        Tracks.Group second=group("b",false,true,audio("b"));
        Tracks initial=new Tracks(Arrays.asList(first,second,group("bad",false,false,audio("bad"))));
        List<MediaTrackHelper.Choice> choices=MediaTrackHelper.choices(initial,C.TRACK_TYPE_AUDIO);
        assertEquals(3,choices.size());
        assertNotEquals(choices.get(0).getKey(),choices.get(1).getKey());
        assertTrue(choices.get(0).getSelected());assertFalse(choices.get(1).getSelected());
        assertFalse(choices.get(2).getSupported());
        assertNotEquals(choices.get(0).getTitle(),choices.get(1).getTitle());
        Tracks updated=new Tracks(Arrays.asList(group("a",false,true,audio("a")),group("b",true,true,audio("b"))));
        List<MediaTrackHelper.Choice> changed=MediaTrackHelper.choices(updated,C.TRACK_TYPE_AUDIO);
        assertEquals(choices.get(0).getKey(),changed.get(0).getKey());
        assertEquals(choices.get(1).getKey(),changed.get(1).getKey());
        assertTrue(changed.get(1).getSelected());
    }
    @Test public void explicitOffAndTrackOverridesDoNotDisturbOtherTypes(){
        Tracks.Group a=group("a",true,true,audio("a")); Tracks.Group b=group("b",false,true,text("b"));
        Tracks tracks=new Tracks(Arrays.asList(a,b));
        TrackSelectionParameters.Builder params=TrackSelectionParameters.DEFAULT_WITHOUT_CONTEXT.buildUpon();
        params.setOverrideForType(new TrackSelectionOverride(a.getMediaTrackGroup(),0));
        assertTrue(TrackSelectionManager.configure(params,tracks,C.TRACK_TYPE_TEXT,null,true,null));
        TrackSelectionParameters off=params.build();
        assertTrue(off.disabledTrackTypes.contains(C.TRACK_TYPE_TEXT));
        assertTrue(off.overrides.containsKey(a.getMediaTrackGroup()));
        MediaTrackHelper.Choice choice=MediaTrackHelper.choices(tracks,C.TRACK_TYPE_TEXT).get(0);
        assertTrue(TrackSelectionManager.configure(params,tracks,C.TRACK_TYPE_TEXT,choice,false,"en"));
        TrackSelectionParameters on=params.build();
        assertFalse(on.disabledTrackTypes.contains(C.TRACK_TYPE_TEXT));
        assertTrue(on.overrides.containsKey(b.getMediaTrackGroup()));
        assertTrue(on.overrides.containsKey(a.getMediaTrackGroup()));
        assertFalse(TrackSelectionManager.configure(params,new Tracks(Arrays.asList(a)),C.TRACK_TYPE_TEXT,choice,false,"en"));
        assertEquals(on,params.build());
    }
}
