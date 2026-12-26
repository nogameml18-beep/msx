package online.whovision.tv.nativeapp;

import java.util.Locale;

/** Human-readable labels derived only from track metadata; no guessed audio/subtitle. */
final class NativeTrackLabels {
    private static final Locale PT = Locale.forLanguageTag("pt-BR");
    private NativeTrackLabels() {}

    static String label(String label,String language,int channels,boolean audio,int ordinal) {
        String name=clean(label);
        // Container default handler names are technical identifiers, not
        // language or track labels. Prefer actual language over these.
        if(name.matches("(?i)(Sound|Audio|Subtitle|Text)Handler"))name="";
        String spoken=languageName(language);
        if(name.isEmpty())name=spoken;
        else if(!spoken.isEmpty()&&!name.toLowerCase(PT).contains(spoken.toLowerCase(PT)))
            name+=" · "+spoken;
        if(name.isEmpty()) name=(audio?"Áudio ":"Legenda ")+ordinal;
        if(audio) {
            String channelName=channels==1?"Mono":channels==2?"Estéreo":channels==6?"5.1":
                    channels==8?"7.1":channels>0?channels+" canais":"";
            if(!channelName.isEmpty())name+=" · "+channelName;
        }
        return name;
    }
    static boolean showAudioSelector(int supportedTracks){return supportedTracks>1;}
    static String preferenceLanguage(String language){
        if(language==null)return "";
        String tag=language.trim().replace('_','-');
        if(tag.length()>35||!tag.matches("(?i)[a-z]{2,3}(?:-[a-z]{4})?(?:-(?:[a-z]{2}|[0-9]{3}))?"))return "";
        Locale parsed=Locale.forLanguageTag(tag);String code=parsed.getLanguage();
        if(code.isEmpty()||code.equals("und")||code.equals("mul")||code.equals("zxx")||languageName(tag).isEmpty())return "";
        return parsed.toLanguageTag();
    }
    static String disambiguate(String name,int ordinal,boolean duplicate) {
        return duplicate?name+" · Faixa "+ordinal:name;
    }
    private static String clean(String label) {
        if(label==null)return "";
        String s=label.replaceAll("[\\p{Cntrl}\\p{Cf}]"," ").trim().replaceAll("\\s+"," ");
        if(s.length()>80)s=s.substring(0,79)+"…";
        return s;
    }
    private static String languageName(String language) {
        if(language==null)return "";
        String tag=language.trim().replace('_','-');
        if(tag.isEmpty()||"und".equalsIgnoreCase(tag)||!tag.matches("(?i)[a-z]{2,3}(-[a-z0-9]{2,8})*"))return "";
        Locale parsed=Locale.forLanguageTag(tag);
        String code=parsed.getLanguage();
        if(code.isEmpty()||"und".equals(code))return "";
        // ISO-639-2 and Android API22 locale data can vary; the two-letter
        // forms below are equivalent metadata, never inferred from a title.
        switch(code) {
            case "por":code="pt";break;
            case "eng":code="en";break;
            case "spa":code="es";break;
            case "jpn":code="ja";break;
            case "fre":case "fra":code="fr";break;
            case "ger":case "deu":code="de";break;
            case "ita":code="it";break;
            case "chi":case "zho":code="zh";break;
            case "kor":code="ko";break;
        }
        Locale display=Locale.forLanguageTag(code+(parsed.getCountry().isEmpty()?"":"-"+parsed.getCountry()));
        String name=clean(display.getDisplayName(PT));
        if(name.isEmpty()||name.equalsIgnoreCase(code)||name.equalsIgnoreCase(tag))return "";
        return name.substring(0,1).toUpperCase(PT)+name.substring(1);
    }
}
