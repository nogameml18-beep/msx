package online.whovision.tv.nativeapp;

import java.util.Locale;

/** Compact, honest labels. Catalog editions never masquerade as decoder tracks. */
final class NativeVodMenu {
    private NativeVodMenu(){}
    static boolean shouldLookup(String kind,String ref,boolean verified,int count){
        return ("movie".equals(kind)||"episode".equals(kind))&&ref!=null&&!ref.isEmpty()&&(!verified||count!=1);
    }
    static String languageEdition(String audio,String subtitles,String quality){
        String result="";
        if("dub".equals(audio)||"dubbed".equals(audio)||"dublado".equals(audio))result="Dublada";
        else if("original".equals(audio))result="Áudio original";
        else if("dual".equals(audio))result="Áudio duplo";
        if("legendado".equals(subtitles))result+=(result.isEmpty()?"":" · ")+"Legendada";
        String q=qualityLabel(quality);
        return result.isEmpty()||q.isEmpty()?result:result+" · "+q;
    }
    static String qualityLabel(String raw){
        String q=raw==null?"":raw.trim().toUpperCase(Locale.ROOT);
        if(q.matches("4K|UHD|2160P"))return "4K";
        if(q.matches("FHD|FULL HD|1080P"))return "FHD";
        if(q.matches("HD|720P"))return "HD";
        if(q.matches("SD|480P|576P"))return "SD";
        if(q.matches("QHD|1440P|2K"))return "QHD";
        return "";
    }
    // A declared HDR badge may be shown only from explicit edition metadata.
    static String catalogQuality(String quality,String name){
        String q=qualityLabel(quality),n=name==null?"":name.toUpperCase(Locale.ROOT);
        if(q.isEmpty()){
            if(n.matches(".*(?<![A-Z0-9])(?:4K|UHD|2160P)(?![A-Z0-9]).*"))q="4K";
            else if(n.matches(".*(?<![A-Z0-9])(?:FHD|FULL HD|1080P)(?![A-Z0-9]).*"))q="FHD";
            else if(n.matches(".*(?<![A-Z0-9])(?:720P|HD)(?![A-Z0-9]).*"))q="HD";
            else if(n.matches(".*(?<![A-Z0-9])(?:480P|SD)(?![A-Z0-9]).*"))q="SD";
        }
        String hdr=n.matches(".*(?<![A-Z0-9])DOLBY[ -]VISION(?![A-Z0-9]).*")?"Dolby Vision":
          n.matches(".*(?<![A-Z0-9])HDR10\\+.*")?"HDR10+":
          n.matches(".*(?<![A-Z0-9])HDR(?:10)?(?![A-Z0-9]).*")?"HDR":"";
        return q.isEmpty()?hdr:hdr.isEmpty()?q:q+" · "+hdr;
    }
    static String measuredResolution(int width,int height){
        if(height<=0)return "";
        if(width>0&&width<height)return width+"×"+height;
        if(width>=7680&&height>=2160)return height+"p (8K)";
        if(width>=3840&&height>=1080)return height+"p (4K)";
        if(height>=1440&&width>=1920)return height+"p (QHD)";
        if(height>=1080)return height+"p (Full HD)";
        if(height>=720)return height+"p (HD)";
        return height+"p";
    }
    static String subtitleLanguage(String mode,String device){
        if("off".equals(mode)||mode==null||mode.isEmpty())return "";
        return NativeTrackLabels.preferenceLanguage("auto".equals(mode)?device:mode);
    }
    static long retryDelay(int http,long retryAfter,int attempts){
        if(attempts>=3||!(http==429||http>=500||http==0)||retryAfter>120000)return -1;
        return Math.max(retryAfter,attempts<=1?2000:4000);
    }
}
