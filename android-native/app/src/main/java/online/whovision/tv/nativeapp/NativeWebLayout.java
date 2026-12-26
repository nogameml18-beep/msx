package online.whovision.tv.nativeapp;

/** Published Android-web dimensions in density-independent native units.
 *  Keep touch/TV geometry separate; do not derive mobile from TV DPI. */
final class NativeWebLayout {
    static final int BG=0xff070910, CHROME=0xff0b0b0f, PANEL=0xff1b1723,
        EDGE=0xff3a304b, TEXT=0xfff5f6fb, MUTED=0xffb1a9bc, ACCENT=0xffb87aff,
        PRIMARY=0xff6d28d9, ICON=0xff8e8e98, SELECTED_ICON=0xffe4bcff,
        SHEET=0xff15111d;
    private NativeWebLayout(){}
    static int contentPadding(boolean tv){return tv?14:12;}
    static int headerButton(int width,boolean tv){return tv?48:width<350?38:42;}
    static int headerLogo(int width,boolean tv){return tv?32:width<350?21:23;}
    static int navHeight(boolean tv){return tv?52:63;}
    static int catalogColumns(int contentWidth,boolean tv){
        if(tv)return NativeReplicaB.contentColumns(contentWidth,true);
        if(contentWidth<290)return 2;
        if(contentWidth>=900)return 5;
        if(contentWidth>=650)return 4;
        return 3;
    }
    static int liveStageHeight(int width,int availableHeight,boolean tv){
        if(tv)return Math.max(150,Math.min(300,width*9/16));
        // Leave room for the current-channel facts, selector and scrollable
        // rows on short handsets. Tall phones retain the web 16:9 stage.
        return Math.max(96,Math.min(width*9/16,Math.max(96,availableHeight-306)));
    }
    static int mobileHeroHeight(int width,int height){
        if(width>height&&height>0)return Math.max(270,Math.min(330,height-95));
        int ideal=Math.round(width*1.38f);
        return Math.max(290,Math.min(Math.min(620,ideal),Math.max(290,height-145)));
    }
    static boolean playableInitialLabel(String name){
        String n=name==null?"":name.trim().replaceFirst("^[^a-zA-Z0-9À-ÿ]+(?=[a-zA-ZÀ-ÿ])","");
        return !n.isEmpty()&&!n.matches("(?iu)^(?:avisos?|comunicado|leia antes|aten[cç][aã]o|banner|an[uú]ncio|propaganda|informativo|publicidade|renove (?:seu|sua)|teste(?: do provedor)?)(?:\\b.*)?$")&&!n.matches("(?iu)^filmes?\\s*(?:e|&|\\+|/)\\s*s[ée]ries?\\s+(?:sempre\\s+)?atualizad[oa]s?\\b.*");
    }
    static String categoryName(String name){return name==null||name.trim().isEmpty()?"Todos":name.trim();}
    static String yearBadge(String year){
        String y=year==null?"":year.trim();
        return y.matches("[0-9]{4}")?y:"";
    }
}
