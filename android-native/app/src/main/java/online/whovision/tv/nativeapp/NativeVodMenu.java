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
    /** Every validated alternate ref remains selectable, even without provider labels.
     * These are catalog descriptions, never claimed decoder tracks or resolutions. */
    static String alternateLabel(boolean qualityMenu,String audio,String subtitles,String quality,String name){
        String edition=languageEdition(audio,subtitles,""),q=catalogQuality(quality,name);
        if(qualityMenu)return q.isEmpty()?(edition.isEmpty()?"Outra fonte · Resolução não informada":edition+" · Resolução não informada")
            :edition.isEmpty()?q:q+" · "+edition;
        return edition.isEmpty()?(q.isEmpty()?"Outra fonte · Idioma não informado":q+" · Idioma não informado")
            :q.isEmpty()?edition:edition+" · "+q;
    }
    static boolean lookupRetryable(int http){
        return http==0||http==408||http==429||http==500||http==502||http==503||http==504;
    }
    static String lookupFailure(int http){
        if(http==401||http==403||http==406)return "Não foi possível confirmar o acesso às versões.";
        if(http==409||http==404)return "Lista alterada ou título indisponível. Volte ao catálogo.";
        if(http==429)return "Consulta temporariamente limitada. Aguarde antes de tentar novamente.";
        if(http==501)return "Esta lista não disponibiliza consulta de versões.";
        return "Não foi possível consultar outras fontes agora.";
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
        if(attempts>=3||!lookupRetryable(http)||retryAfter>120000)return -1;
        return Math.max(http==429&&retryAfter<=0?30000L:retryAfter,attempts<=1?2000:4000);
    }
}
