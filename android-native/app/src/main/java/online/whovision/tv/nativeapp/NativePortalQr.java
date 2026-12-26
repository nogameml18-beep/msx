package online.whovision.tv.nativeapp;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.view.View;
/** QR for the same public administrative portal used by the published Web client.
 * Generated from https://painel.whovision.online/admin, QR version 4/M.
 * The matrix contains no MAC, account or credential. */
final class NativePortalQr extends View {
    static final String URL="https://painel.whovision.online/admin";
    private static final String[] MATRIX={
        "111111100001001100110011001111111",
        "100000100001100101001111101000001",
        "101110100110001011010001001011101",
        "101110100000110001010101001011101",
        "101110100011000011010110001011101",
        "100000101110000000001111001000001",
        "111111101010101010101010101111111",
        "000000000101100001111110100000000",
        "100101101101011110011110110100000",
        "010111010101000010001000111100011",
        "111000100010100001010110111110101",
        "100110000011001111011001101011001",
        "001110100111100100010001001011001",
        "111011000001000110000011010000011",
        "101111100100001000001101011001110",
        "010110011001100101110101001010010",
        "011010100010001001011110101010010",
        "000110010110110010000111100101010",
        "110100110011000010101010010000111",
        "010010001101101001111101001100011",
        "100001101000111111100010111010011",
        "011000011011101110111111110100111",
        "111010101101110101001111111011101",
        "010001010011010010000111111011001",
        "101101110110001111110101111110011",
        "000000001111010000011011100011001",
        "111111100101011000001100101011100",
        "100000101101110010001000100010000",
        "101110100111110110000010111111001",
        "101110101111110101011001001010110",
        "101110100111001001000010100011101",
        "100000100110100111000110000000000",
        "111111101011000010000101110011010"
    };
    private final Paint paint=new Paint();
    NativePortalQr(Context context){super(context);setContentDescription("QR Code para o portal de gerenciamento do WhoVision");}
    @Override protected void onDraw(Canvas c){
        super.onDraw(c);c.drawColor(Color.WHITE);
        // Four-module mandatory quiet zone, integer module size: sharp at all densities.
        int unit=Math.max(1,Math.min(getWidth(),getHeight())/(MATRIX.length+8));
        int x=(getWidth()-MATRIX.length*unit)/2,y=(getHeight()-MATRIX.length*unit)/2;
        paint.setColor(Color.BLACK);paint.setAntiAlias(false);
        for(int row=0;row<MATRIX.length;row++)for(int col=0;col<MATRIX[row].length();col++)
            if(MATRIX[row].charAt(col)=='1')c.drawRect(x+col*unit,y+row*unit,x+(col+1)*unit,y+(row+1)*unit,paint);
    }
}
