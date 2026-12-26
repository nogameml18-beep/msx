package online.whovision.tv.nativeapp;

/** Presentation-only policy. Never chooses a source, rendition, engine or retry. */
final class NativeLivePresentation {
    private NativeLivePresentation(){}
    static boolean acceptsHandoff(String engine,String remembered){
        if("exo".equals(engine))return true;
        return "auto".equals(engine)&&!(remembered!=null&&(remembered.startsWith("vlc|")||remembered.startsWith("web|")));
    }
    static boolean sameScope(boolean sameSession,String expectedProfile,String actualProfile,String expectedRef,String actualRef){
        return sameSession&&expectedProfile!=null&&expectedProfile.equals(actualProfile)&&expectedRef!=null&&!expectedRef.isEmpty()&&expectedRef.equals(actualRef);
    }
    static String aspectMode(String explicit,boolean legacyCover,int legacyZoom){
        if("auto".equals(explicit)||"contain".equals(explicit)||"cover".equals(explicit)||"manual".equals(explicit))return explicit;
        return legacyZoom>100?"manual":legacyCover?"cover":"auto";
    }
    static boolean autoCover(int vw,int vh,float pixel,int aw,int ah){
        if(vw<=0||vh<=0||aw<=0||ah<=0||pixel<=0||Float.isNaN(pixel)||Float.isInfinite(pixel))return false;
        double video=vw*(double)pixel/vh,area=aw/(double)ah;
        return Math.max(video/area,area/video)<=1.08;
    }
    static boolean cover(String mode,boolean pip,int vw,int vh,float pixel,int aw,int ah){
        return !pip&&("cover".equals(mode)||"auto".equals(mode)&&autoCover(vw,vh,pixel,aw,ah));
    }
    static float scale(String mode,int zoom,boolean pip){
        return !pip&&"manual".equals(mode)&&(zoom==110||zoom==120||zoom==130||zoom==150)?zoom/100f:1f;
    }
    static int circleDp(boolean tv){return tv?52:48;}
    static int cellDp(boolean tv){return tv?76:64;}
    static boolean showClock(boolean tv,int widthDp){return tv||widthDp>=720;}
}
