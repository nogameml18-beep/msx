package online.whovision.tv;

import java.net.InetAddress;
import java.net.UnknownHostException;
import java.util.Arrays;
import java.util.List;
import okhttp3.Dns;
import okhttp3.HttpUrl;

/** Native client reads public authorised URLs; internal/local targets are never dialed. */
final class M3uNetworkPolicy {
    static final List<Integer> PORTS=Arrays.asList(80,443,2052,2053,2082,2083,2086,2087,
        2095,2096,8000,8001,8080,8081,8082,8443,8880,9000,10000,25461,25462,25463);
    static boolean publicAddress(InetAddress ip) {
        if(ip.isAnyLocalAddress()||ip.isLoopbackAddress()||ip.isLinkLocalAddress()
                ||ip.isSiteLocalAddress()||ip.isMulticastAddress())return false;
        byte[] a=ip.getAddress();
        int x=a[0]&255,y=a[1]&255,z=a.length>2?a[2]&255:0;
        if(a.length==4) return !(x==0||x==10||x==127||x>=224||
            x==100&&y>=64&&y<=127||x==169&&y==254||x==172&&y>=16&&y<=31||
            x==192&&(y==168||y==0&&(z==0||z==2)||y==88&&z==99)||
            x==198&&(y==18||y==19||y==51&&z==100)||x==203&&y==0&&z==113);
        if(a.length!=16||(x&0xe0)!=0x20)return false;
        // Reject transition, documentation, Teredo and special purpose ranges.
        return !(x==0x20&&y==0x02||x==0x20&&y==0x01&&
                ((a[2]&255)==0||(a[2]&255)==0x0d&&(a[3]&255)==0xb8));
    }
    static final Dns PUBLIC_DNS=hostname->{
        List<InetAddress> addresses=Dns.SYSTEM.lookup(hostname);
        if(addresses.isEmpty())throw new UnknownHostException("DNS indisponível.");
        for(InetAddress address:addresses)
            if(!publicAddress(address))throw new UnknownHostException("Destino não público.");
        return addresses;
    };
    static HttpUrl parse(String raw) {
        if(raw==null||raw.length()>4000)return null;
        for(int i=0;i<raw.length();i++)if(raw.charAt(i)<=32||raw.charAt(i)=='\\')return null;
        HttpUrl u=HttpUrl.parse(raw);
        if(u==null||!PORTS.contains(u.port())||!u.username().isEmpty()||!u.password().isEmpty()||u.fragment()!=null)
            return null;
        String host=u.host();
        if(host.indexOf(':')>=0||host.matches("[0-9.]+")){
            try{if(!publicAddress(InetAddress.getByName(host)))return null;}
            catch(UnknownHostException e){return null;}
        }
        return u;
    }
    static HttpUrl redirect(HttpUrl current,String location) {
        if(location==null||location.length()>4000)return null;
        HttpUrl resolved=current.resolve(location);
        HttpUrl target=resolved==null?null:parse(resolved.toString());
        if(target==null||current.isHttps()&&!target.isHttps())return null;
        return target;
    }
    private M3uNetworkPolicy(){}
}
