package online.whovision.tv.nativeapp;
/** Pure design policy shared by touch, tablet, TV and low-memory Fire OS. */
final class NativeDisplay {
    static int columns(int widthDp,boolean tv){if(tv)return widthDp>=1350?7:widthDp>=930?6:4;return widthDp>=1050?6:widthDp>=700?5:widthDp>=500?4:3;}
    static int posterHeight(int width){return Math.max(1,Math.round(width*1.5f));}
    static boolean fire(String manufacturer,String model){return "Amazon".equalsIgnoreCase(manufacturer)&&model!=null&&model.toUpperCase(java.util.Locale.US).startsWith("AFT");}
}
