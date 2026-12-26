package online.whovision.tv.nativeapp;

import java.util.Locale;

/** UI-only description of the real updater stages. Never decides authorization or installation. */
final class NativeUpdatePresentation {
    enum Stage { OFFER, DOWNLOAD, VERIFY, READY, ERROR, NOTICE }
    static int percent(long received,long expected){
        if(expected<=0||received<0)return -1;
        if(received>=expected)return 100;
        return (int)(received*100d/expected);
    }
    static String size(long bytes){
        if(bytes<0)return "—";
        if(bytes<1024L*1024)return String.format(Locale.forLanguageTag("pt-BR"),"%.0f KB",bytes/1024d);
        return String.format(Locale.forLanguageTag("pt-BR"),"%.1f MB",bytes/(1024d*1024d));
    }
    /** Private preview suffix is an implementation detail, not part of the display label.
     * The updater still retains the exact server version name and policy metadata. */
    static String displayVersion(String raw){
        if(raw==null)return "";
        String value=raw.trim();
        return value.matches("[0-9]+\\.[0-9]+\\.[0-9]+-native-preview-debug")
            ?value.substring(0,value.length()-"-native-preview-debug".length()):value;
    }
    static String notes(String raw){
        if(raw==null)return "";
        String clean=raw.replace("\r\n","\n").replace('\r','\n').replaceAll("[\\p{Cc}&&[^\\n\\t]]","").trim();
        StringBuilder out=new StringBuilder();int used=0;
        for(String line:clean.split("\n")){
            line=line.trim();if(line.isEmpty())continue;if(used++==6)break;
            if(out.length()>0)out.append('\n');out.append(line);
            if(out.length()>750)break;
        }
        if(out.length()>750){int end=750;if(Character.isHighSurrogate(out.charAt(end-1)))end--;out.setLength(end);out.append('…');}
        else if(used>6)out.append('\n').append('…');
        return out.toString();
    }
    static String title(Stage stage){
        switch(stage){
            case OFFER:return "Nova versão do WhoVision";
            case DOWNLOAD:return "Baixando atualização";
            case VERIFY:return "Verificando segurança";
            case READY:return "Atualização pronta";
            case ERROR:return "Atualização não concluída";
            default:return "Atualizações do WhoVision";
        }
    }
    static String detail(Stage stage){
        switch(stage){
            case OFFER:return "Atualize o aplicativo sem perder suas preferências.";
            case DOWNLOAD:return "Recebendo o arquivo oficial. Aguarde a conclusão do download.";
            case VERIFY:return "Conferindo o arquivo e a assinatura do aplicativo.";
            case READY:return "Arquivo e assinatura verificados. Abrindo o instalador do Android para confirmar.";
            case ERROR:return "Sua versão atual continua intacta.";
            default:return "";
        }
    }
    private NativeUpdatePresentation(){}
}
