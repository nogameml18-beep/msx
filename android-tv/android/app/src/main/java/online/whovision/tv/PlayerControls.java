package online.whovision.tv;

import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.ColorDrawable;
import android.text.TextUtils;
import android.view.ContextThemeWrapper;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.Window;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.SeekBar;
import android.widget.ScrollView;
import android.widget.TextView;

import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.widget.TooltipCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowCompat;
import androidx.media3.common.C;
import androidx.media3.common.Format;
import androidx.media3.common.Player;
import androidx.media3.common.TrackSelectionOverride;
import androidx.media3.common.Tracks;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;
import java.util.ArrayList;

@UnstableApi
final class PlayerControls extends FrameLayout {
    private static final int PURPLE = 0xffa878ff;
    private static final int PURPLE_RING = 0xffbd9aff;
    private final boolean live, tv, liveActions;
    private final long guideStart, guideEnd;
    private ProgressBar guideProgress;
    private ImageButton channels, pictureInPicture;
    private final FrameLayout chrome;
    private final LinearLayout header, transport, bottom, times, actionRow, failure;
    private final View topScrim, bottomScrim;
    private final ImageButton back, minus, toggle, plus, lock, tracksButton, fit;
    private final TextView elapsed, duration, status, feedback;
    private final Button retry, unlock;
    private final SeekBar seek;
    private final ProgressBar buffering;
    private Player player;
    private AlertDialog trackDialog;
    private boolean retainedFrame;
    private Insets safe = Insets.NONE;
    private PlayerOverlayPolicy.Geometry geometry;
    private boolean locked, dragging, visible, remoteInput, reconnecting;
    private boolean hasAudio, hasText;
    private int scale, swallowedKey, centerShift;
    private final Runnable hide = () -> {
        if (canAutoHide()) hideChrome(false);
    };
    private final Runnable hideUnlock = () -> unlockChipVisibility(false);
    private final Runnable hideFeedback = () -> feedbackVisibility(false);
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (player == null || !visible) return;
            renderProgress();
            postDelayed(this, 500);
        }
    };
    private final Player.Listener events = new Player.Listener() {
        @Override public void onEvents(Player p, Player.Events changes) {
            if (p != player) return;
            if (changes.contains(Player.EVENT_IS_PLAYING_CHANGED) ||
                    changes.contains(Player.EVENT_PLAYBACK_STATE_CHANGED) ||
                    changes.contains(Player.EVENT_PLAY_WHEN_READY_CHANGED)) {
                refreshPlayback();
                if (!locked && !p.getPlayWhenReady() && !failure.isShown()) showChrome(false);
                else scheduleHide();
            }
            if (changes.contains(Player.EVENT_POSITION_DISCONTINUITY) || changes.contains(Player.EVENT_TIMELINE_CHANGED))
                renderProgress();
        }
    };

    PlayerControls(PlayerActivity activity, PlayerView video, boolean live, Runnable restart) {
        super(activity);
        this.live = live;
        liveActions = live && activity.getIntent().getBooleanExtra("liveActions", false);
        guideStart = activity.getIntent().getLongExtra("epgStart", 0);
        guideEnd = activity.getIntent().getLongExtra("epgEnd", 0);
        tv = MainActivity.isTelevision(activity);
        remoteInput = tv;
        setClipChildren(false);

        chrome = new FrameLayout(activity);
        chrome.setId(R.id.wv_player_chrome);
        chrome.setClipChildren(false);
        addView(chrome, new LayoutParams(-1, -1));
        topScrim = scrim(0xb3000000, 0x00000000, Gravity.TOP);
        bottomScrim = scrim(0x00000000, 0xd1000000, Gravity.BOTTOM);

        header = row(Gravity.CENTER_VERTICAL);
        header.setId(R.id.wv_player_header);
        chrome.addView(header, new LayoutParams(-1, -2, Gravity.TOP));
        back = icon(header, R.id.wv_player_back, R.drawable.wv_player_ic_back, "Voltar", activity::finish);
        String title = activity.getIntent().getStringExtra("title");
        String sub = activity.getIntent().getStringExtra("subtitle");
        TextView name = label((title == null ? "" : title) + (TextUtils.isEmpty(sub) ? "" : "  ·  " + sub));
        name.setId(R.id.wv_player_title);
        name.setTextSize(tv ? 23 : 17);
        name.setTypeface(null, Typeface.BOLD);
        name.setSingleLine(true);
        name.setEllipsize(TextUtils.TruncateAt.END);
        FrameLayout titleSpace = new FrameLayout(activity);
        LinearLayout.LayoutParams spaceParams = new LinearLayout.LayoutParams(0, -1, 1);
        spaceParams.setMarginStart(dp(12));
        header.addView(titleSpace, spaceParams);
        LinearLayout titleLine = row(Gravity.CENTER_VERTICAL);
        titleSpace.addView(titleLine, new LayoutParams(-2, -2, Gravity.START | Gravity.CENTER_VERTICAL));
        LinearLayout.LayoutParams titleParams = new LinearLayout.LayoutParams(-2, -2, 1);
        titleParams.setMarginEnd(dp(10));
        titleLine.addView(name, titleParams);
        TextView badge = label("AO VIVO");
        badge.setId(R.id.wv_player_live);
        badge.setTextSize(tv ? 12 : 10);
        badge.setTypeface(null, Typeface.BOLD);
        badge.setPadding(dp(8), dp(4), dp(8), dp(4));
        badge.setBackground(shape(0xd421182b, 12, false));
        GradientDrawable liveDot = shape(0xffff3459, 8, false);
        liveDot.setBounds(0, 0, dp(7), dp(7));
        badge.setCompoundDrawablesRelative(liveDot, null, null, null);
        badge.setCompoundDrawablePadding(dp(6));
        badge.setVisibility(live ? VISIBLE : GONE);
        titleLine.addView(badge);
        if (liveActions && activity.canOfferLivePictureInPicture()) {
            pictureInPicture = icon(header, R.id.wv_live_pip, R.drawable.wv_live_ic_pip, "Janela flutuante", () -> {
                if (!activity.enterLivePictureInPicture())
                    flash("Janela flutuante indisponível", Gravity.CENTER_HORIZONTAL, 1800);
            });
        }

        transport = row(Gravity.CENTER);
        transport.setId(R.id.wv_player_center);
        chrome.addView(transport, new LayoutParams(-2, -2, Gravity.CENTER));
        minus = live ? null : icon(transport, R.id.wv_player_minus, R.drawable.wv_player_ic_minus, "Voltar 10 segundos", () -> skip(-1, true));
        toggle = icon(transport, R.id.wv_player_toggle, R.drawable.wv_player_ic_play, "Reproduzir", this::togglePlay);
        plus = live ? null : icon(transport, R.id.wv_player_plus, R.drawable.wv_player_ic_plus, "Avançar 10 segundos", () -> skip(1, true));

        bottom = column(Gravity.CENTER);
        bottom.setId(R.id.wv_player_bottom);
        chrome.addView(bottom, new LayoutParams(-1, -2, Gravity.BOTTOM));
        seek = new SeekBar(activity);
        seek.setId(R.id.wv_player_seek);
        seek.setContentDescription("Posição da reprodução");
        seek.setMax(1000);
        seek.setKeyProgressIncrement(15);
        seek.setSplitTrack(false);
        seek.setThumbTintList(ColorStateList.valueOf(PURPLE_RING));
        seek.setProgressTintList(ColorStateList.valueOf(PURPLE));
        seek.setSecondaryProgressTintList(ColorStateList.valueOf(0x85bfa4ee));
        seek.setProgressBackgroundTintList(ColorStateList.valueOf(0x70ffffff));
        seek.setVisibility(live ? GONE : VISIBLE);
        seek.setOnFocusChangeListener((v, on) -> {
            paintFocus(v);
            scheduleHide();
        });
        bottom.addView(seek, new LinearLayout.LayoutParams(-1, dp(26)));
        times = row(Gravity.CENTER_VERTICAL);
        times.setVisibility(live ? GONE : VISIBLE);
        times.setPadding(dp(6), 0, dp(6), 0);
        bottom.addView(times, new LinearLayout.LayoutParams(-1, dp(17)));
        elapsed = label("");
        elapsed.setId(R.id.wv_player_elapsed);
        elapsed.setTextSize(tv ? 14 : 12);
        elapsed.setTypeface(Typeface.MONOSPACE);
        times.addView(elapsed, new LinearLayout.LayoutParams(0, -2, 1));
        duration = label("");
        duration.setId(R.id.wv_player_duration);
        duration.setTextSize(tv ? 14 : 12);
        duration.setTypeface(Typeface.MONOSPACE);
        times.addView(duration, new LinearLayout.LayoutParams(-2, -2));
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar bar) {
                dragging = true;
                removeCallbacks(hide);
            }
            @Override public void onProgressChanged(SeekBar bar, int value, boolean user) {
                if (!user || !seekable()) return;
                long target = PlayerOverlayPolicy.position(player.getDuration(), value);
                elapsed.setText(PlayerOverlayPolicy.clock(target));
                // Accessibility increments/keys have no touch-tracking lifecycle.
                if (!dragging) {
                    player.seekTo(target);
                    scheduleHide();
                }
            }
            @Override public void onStopTrackingTouch(SeekBar bar) {
                if (seekable()) player.seekTo(PlayerOverlayPolicy.position(player.getDuration(), bar.getProgress()));
                dragging = false;
                showChrome(false);
            }
        });
        if (liveActions) {
            String now = LiveOverlayPolicy.label(activity.getIntent().getStringExtra("epgNow"));
            String next = LiveOverlayPolicy.label(activity.getIntent().getStringExtra("epgNext"));
            TextView current = guideLabel(now.isEmpty() ? "Programação indisponível" : now, true);
            bottom.addView(current, new LinearLayout.LayoutParams(-1, dp(23)));
            guideProgress = new ProgressBar(activity, null, android.R.attr.progressBarStyleHorizontal);
            guideProgress.setProgressTintList(ColorStateList.valueOf(PURPLE));
            guideProgress.setProgressBackgroundTintList(ColorStateList.valueOf(0x66ffffff));
            guideProgress.setVisibility(LiveOverlayPolicy.progress(guideStart, guideEnd, System.currentTimeMillis()) < 0 ? GONE : VISIBLE);
            guideProgress.setContentDescription("Progresso do programa atual");
            bottom.addView(guideProgress, new LinearLayout.LayoutParams(-1, dp(6)));
            if (!next.isEmpty()) bottom.addView(guideLabel("A SEGUIR  ·  " + next, false),
                new LinearLayout.LayoutParams(-1, dp(23)));
        }
        actionRow = row(Gravity.CENTER);
        bottom.addView(actionRow);
        if (liveActions) {
            channels = action(R.id.wv_live_channels, R.drawable.wv_live_ic_channels, "Ao vivo",
                () -> activity.requestLiveExit("channels"));
            ImageButton favorite = action(R.id.wv_live_favorite, R.drawable.wv_live_ic_star, "Favoritar", () -> {});
            favorite.setSelected(activity.getIntent().getBooleanExtra("liveFavorite", false));
            updateFavorite(favorite);
            favorite.setOnClickListener(v -> {
                favorite.setSelected(!favorite.isSelected());
                updateFavorite(favorite);
                activity.toggleLiveFavorite();
                scheduleHide();
            });
            action(R.id.wv_live_schedule, R.drawable.wv_live_ic_guide, "Programação",
                this::showSchedule);
        }
        lock = action(R.id.wv_player_lock, R.drawable.wv_player_ic_lock, "Travar", this::lockScreen);
        tracksButton = action(R.id.wv_player_tracks, R.drawable.wv_player_ic_tracks, "Áudio / Legendas", this::chooseTracks);
        showTracks(false);
        if (liveActions) ((View) lock.getParent()).setVisibility(GONE);
        int[] modes = {AspectRatioFrameLayout.RESIZE_MODE_FIT, AspectRatioFrameLayout.RESIZE_MODE_FILL, AspectRatioFrameLayout.RESIZE_MODE_ZOOM};
        String[] modesText = {"Ajustar", "Preencher", "Zoom"};
        fit = action(R.id.wv_player_fit, R.drawable.wv_player_ic_fit, fitLabel(), () -> {
            scale = (scale + 1) % modes.length;
            video.setResizeMode(modes[scale]);
            fitDescription(modesText[scale]);
            flash(modesText[scale], Gravity.CENTER_HORIZONTAL, 1200);
        });
        fitDescription(modesText[0]);
        if (liveActions) {
            action(R.id.wv_live_reload, R.drawable.wv_live_ic_reload, "Recarregar", restart);
            action(R.id.wv_live_diagnostics, R.drawable.wv_live_ic_info, "Diagnóstico", this::diagnostics);
            channels.setNextFocusUpId(toggle.getId());
        }
        back.setNextFocusDownId(toggle.getId());
        toggle.setNextFocusUpId(back.getId());
        toggle.setNextFocusDownId(liveActions ? channels.getId() : live ? lock.getId() : seek.getId());
        lock.setNextFocusUpId(live ? toggle.getId() : seek.getId());
        seek.setNextFocusUpId(toggle.getId());
        seek.setNextFocusDownId(lock.getId());

        buffering = new ProgressBar(activity);
        buffering.setIndeterminateTintList(ColorStateList.valueOf(PURPLE));
        buffering.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(buffering, new LayoutParams(dp(30), dp(30), Gravity.CENTER));
        buffering.setVisibility(GONE);
        if (!live) action(R.id.wv_vod_diagnostics, R.drawable.wv_vod_ic_info, "Diagnóstico", this::showVodDiagnostics);
        status = label("Reconectando…");
        pill(status);
        addView(status, new LayoutParams(-2, -2, Gravity.CENTER));
        status.setVisibility(GONE);
        feedback = label("");
        pill(feedback);
        feedback.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(feedback, new LayoutParams(-2, -2, Gravity.CENTER));
        feedback.setVisibility(GONE);

        unlock = textButton(null, "Tela travada • Toque para destravar", this::unlockScreen);
        unlock.setId(R.id.wv_player_unlock);
        addView(unlock, new LayoutParams(-2, dp(48), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL));
        unlock.setVisibility(GONE);

        failure = column(Gravity.CENTER);
        failure.setPadding(dp(20), dp(12), dp(20), dp(12));
        failure.setBackgroundColor(0xff100d19);
        TextView explanation = label("Não foi possível reproduzir. Verifique a conexão e tente novamente.");
        explanation.setGravity(Gravity.CENTER);
        failure.addView(explanation);
        LinearLayout actions = row(Gravity.CENTER);
        failure.addView(actions);
        retry = textButton(actions, "Tentar novamente", restart);
        textButton(actions, "Diagnóstico", live ? this::diagnostics : this::showVodDiagnostics);
        textButton(actions, "Voltar", activity::finish);
        addView(failure, new LayoutParams(-1, -1));
        failure.setVisibility(GONE);
        chrome.setVisibility(INVISIBLE);
        place(dp(400));

        GestureDetector gestures = new GestureDetector(activity, new GestureDetector.SimpleOnGestureListener() {
            @Override public boolean onDown(MotionEvent e) { return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent e) {
                if (locked) revealUnlock(false);
                else if (visible && player != null && player.isPlaying() && !dragging) hideChrome(false);
                else showChrome(false);
                return true;
            }
            @Override public boolean onDoubleTap(MotionEvent e) {
                if (locked) revealUnlock(false);
                else {
                    int direction = PlayerOverlayPolicy.doubleTapDirection(e.getX(), getWidth(), live, false, seekable());
                    if (direction != 0) {
                        skip(direction, false);
                        flash(direction < 0 ? "-10s" : "+10s", direction < 0 ? Gravity.LEFT : Gravity.RIGHT, 850);
                    } else if (live) showChrome(false);
                }
                return true;
            }
        });
        setOnTouchListener((view, event) -> !failure.isShown() && gestures.onTouchEvent(event));
        ViewCompat.setOnApplyWindowInsetsListener(this, (v, insets) -> {
            safe = insets.getInsets(WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.systemBars() |
                WindowInsetsCompat.Type.mandatorySystemGestures());
            place(getHeight() > 0 ? getHeight() : dp(400));
            return insets;
        });
    }

    @Override public boolean dispatchTouchEvent(MotionEvent event) {
        if (event.getActionMasked() == MotionEvent.ACTION_DOWN && remoteInput) {
            remoteInput = false;
            repaintFocused();
        }
        return super.dispatchTouchEvent(event);
    }

    @Override protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        if (height > 0) {
            // Use the measured size after the layout pass; reflow once only on size/insets changes.
            post(() -> place(height));
        }
    }

    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }

    private void place(int height) {
        int safeHeightDp = Math.round((height - safe.top - safe.bottom) / getResources().getDisplayMetrics().density);
        geometry = PlayerOverlayPolicy.geometry(safeHeightDp, tv);
        int inset = dp(geometry.horizontalDp);
        LayoutParams top = new LayoutParams(-1, dp(geometry.headerDp), Gravity.TOP);
        top.setMargins(safe.left + inset, safe.top, safe.right + inset, 0);
        header.setLayoutParams(top);
        LayoutParams center = new LayoutParams(-2, -2, Gravity.CENTER);
        // Stay centered on normal TV/phone viewports, but preserve a gap between
        // rows on a shorter landscape viewport or when transient bars appear.
        centerShift = dp(geometry.center(safeHeightDp, live, liveActions) - safeHeightDp / 2);
        center.setMargins(safe.left / 2, safe.top / 2 + Math.max(0, centerShift), safe.right / 2,
            safe.bottom / 2 + Math.max(0, -centerShift));
        transport.setLayoutParams(center);
        LayoutParams floor = new LayoutParams(-1, -2, Gravity.BOTTOM);
        floor.setMargins(safe.left + inset, 0, safe.right + inset, safe.bottom + dp(geometry.verticalDp));
        bottom.setLayoutParams(floor);
        topScrim.setLayoutParams(new LayoutParams(-1, safe.top + dp(geometry.headerDp + 38), Gravity.TOP));
        bottomScrim.setLayoutParams(new LayoutParams(-1, safe.bottom + dp(geometry.bottomDp + 48), Gravity.BOTTOM));
        LayoutParams chip = new LayoutParams(-2, dp(48), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        chip.setMargins(safe.left / 2, 0, safe.right / 2, safe.bottom + dp(12));
        unlock.setLayoutParams(chip);
        for (ImageButton b : new ImageButton[]{back, minus, toggle, plus, lock, tracksButton, fit, pictureInPicture}) {
            if (b == null) continue;
            int size = b == toggle ? geometry.playDp : b == back || b == minus || b == plus ? geometry.sideDp : 48;
            LinearLayout.LayoutParams bp = new LinearLayout.LayoutParams(dp(size), dp(size));
            int margin = b == minus || b == plus ? dp(16) : (b == toggle || b == back ? 0 : dp(6));
            bp.setMargins(margin, 0, margin, 0);
            b.setLayoutParams(bp);
            int pad = dp((size - (b == toggle ? 29 : 24)) / 2);
            b.setPadding(pad, pad, pad, pad);
        }
        boolean compact = geometry.playDp == 48;
        seek.getLayoutParams().height = dp(compact ? 20 : 27);
        times.getLayoutParams().height = dp(compact ? 15 : 17);
        requestLayout();
        alignBuffering();
    }

    private View scrim(int first, int last, int gravity) {
        View gradient = new View(getContext());
        gradient.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        gradient.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM, new int[]{first, last}));
        chrome.addView(gradient, new LayoutParams(-1, 0, gravity));
        return gradient;
    }

    private TextView guideLabel(String value, boolean primary) {
        TextView text = label(value);
        text.setSingleLine(true);
        text.setEllipsize(TextUtils.TruncateAt.END);
        text.setTextSize(primary ? 16 : 12);
        if (primary) text.setTypeface(null, Typeface.BOLD);
        else text.setTextColor(0xffe2d8ef);
        return text;
    }

    private void updateFavorite(ImageButton favorite) {
        favorite.setImageTintList(ColorStateList.valueOf(favorite.isSelected() ? PURPLE_RING : Color.WHITE));
        String name = favorite.isSelected() ? "Remover dos favoritos" : "Favoritar";
        favorite.setContentDescription(name);
        TooltipCompat.setTooltipText(favorite, name);
        LinearLayout stack = (LinearLayout) favorite.getParent();
        ((TextView) stack.getChildAt(1)).setText(favorite.isSelected() ? "Favorito" : "Favoritar");
    }

    private void showSchedule() {
        PlayerActivity activity = (PlayerActivity) getContext();
        String now = LiveOverlayPolicy.label(activity.getIntent().getStringExtra("epgNow"));
        String next = LiveOverlayPolicy.label(activity.getIntent().getStringExtra("epgNext"));
        String schedule = "AGORA\n" + (now.isEmpty() ? "Programação indisponível" : now) +
            "\n\nA SEGUIR\n" + (next.isEmpty() ? "Sem informação" : next);
        showReadablePanel("Programação", schedule, "Abrir guia completo",
            () -> activity.requestLiveExit("schedule"));
    }

    private void diagnostics() {
        if (player == null) return;
        String state = LiveOverlayPolicy.status(reconnecting, failure.isShown(), player.isPlaying(),
            player.getPlaybackState() == Player.STATE_BUFFERING);
        showReadablePanel("Diagnóstico", state + "\n\n" + diagnosticReport(), null, null);
    }

    private TextView label(String value) {
        TextView view = new TextView(getContext());
        view.setTextColor(Color.WHITE);
        view.setText(value);
        view.setTextSize(15);
        return view;
    }

    private void pill(TextView view) {
        view.setPadding(dp(14), dp(6), dp(14), dp(6));
        view.setBackground(shape(0xe5231937, 20, false));
    }

    private LinearLayout row(int gravity) {
        LinearLayout layout = new LinearLayout(getContext());
        layout.setGravity(gravity);
        layout.setOrientation(LinearLayout.HORIZONTAL);
        return layout;
    }

    private LinearLayout column(int gravity) {
        LinearLayout layout = new LinearLayout(getContext());
        layout.setGravity(gravity);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private GradientDrawable shape(int color, int corner, boolean focus) {
        GradientDrawable result = new GradientDrawable();
        result.setColor(color);
        result.setCornerRadius(dp(corner));
        if (focus) result.setStroke(dp(2), PURPLE_RING);
        return result;
    }

    private void paintFocus(View view) {
        boolean highlighted = remoteInput && view.hasFocus();
        if (view == seek) {
            view.setBackground(highlighted ? shape(0x161f1045, 8, true) : null);
        } else {
            view.setBackground(shape(highlighted ? 0xc25a28ae : 0x75311649, 100, highlighted));
        }
    }

    private void repaintFocused() {
        View focus = findFocus();
        if (focus == seek || focus instanceof ImageButton || focus instanceof Button) paintFocus(focus);
    }

    private ImageButton icon(LinearLayout parent, int id, int res, String label, Runnable action) {
        ImageButton button = new ImageButton(getContext());
        button.setId(id);
        button.setImageResource(res);
        button.setImageTintList(ColorStateList.valueOf(Color.WHITE));
        button.setScaleType(ImageView.ScaleType.FIT_CENTER);
        button.setContentDescription(label);
        TooltipCompat.setTooltipText(button, label);
        button.setFocusable(true);
        button.setOnFocusChangeListener((v, on) -> {
            paintFocus(v);
            scheduleHide();
        });
        paintFocus(button);
        button.setOnClickListener(v -> {
            action.run();
            scheduleHide();
        });
        parent.addView(button, new LinearLayout.LayoutParams(dp(48), dp(48)));
        return button;
    }

    private ImageButton action(int id, int res, String title, Runnable run) {
        LinearLayout stack = column(Gravity.CENTER);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-2, -2);
        int spacing = liveActions ? 3 : 5;
        lp.setMargins(dp(spacing), 0, dp(spacing), 0);
        actionRow.addView(stack, lp);
        ImageButton button = icon(stack, id, res, title, run);
        TextView text = label(title);
        text.setGravity(Gravity.CENTER);
        text.setTextSize(liveActions ? 10 : 11);
        text.setSingleLine(true);
        text.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        stack.addView(text, new LinearLayout.LayoutParams(-2, dp(15)));
        return button;
    }

    private void showTracks(boolean shown) {
        tracksButton.setVisibility(shown ? VISIBLE : GONE);
        ((View) tracksButton.getParent()).setVisibility(shown ? VISIBLE : GONE);
    }

    private Button textButton(LinearLayout parent, String label, Runnable action) {
        Button button = new Button(getContext());
        button.setAllCaps(false);
        button.setText(label);
        button.setTextColor(Color.WHITE);
        button.setPadding(dp(14), 0, dp(14), 0);
        button.setOnFocusChangeListener((v, on) -> paintFocus(v));
        paintFocus(button);
        button.setOnClickListener(v -> action.run());
        if (parent != null) {
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, dp(48));
            params.setMargins(dp(4), dp(6), dp(4), 0);
            parent.addView(button, params);
        }
        return button;
    }

    private String fitLabel() {
        return live ? "Tela / Zoom" : "Tela cheia";
    }

    private void fitDescription(String mode) {
        fit.setContentDescription(fitLabel() + ": " + mode);
        TooltipCompat.setTooltipText(fit, fitLabel() + ": " + mode);
    }

    private void showVodDiagnostics() {
        if (player != null) showReadablePanel("Diagnóstico", diagnosticReport(), null, null);
    }

    private String diagnosticReport() {
        return ((PlayerActivity) getContext()).mediaDiagnostics();
    }

    void vodFirstFrame() {
        retainedFrame = true;
        refreshPlayback();
    }

    void attach(Player attached) {
        if (player != null) player.removeListener(events);
        player = attached;
        player.addListener(events);
        refreshPlayback();
    }

    void detach() {
        if (player != null) player.removeListener(events);
        player = null;
        retainedFrame = false;
        chrome.animate().cancel();
        if (trackDialog != null) trackDialog.dismiss();
        removeCallbacks(tick);
        removeCallbacks(hide);
        removeCallbacks(hideUnlock);
        removeCallbacks(hideFeedback);
    }

    void presentationReady() {
        if (tv && visible && !locked && !failure.isShown()) showChrome(true);
        refreshPlayback();
    }

    void ready() {
        failure.setVisibility(GONE);
        reconnecting = false;
        status.setVisibility(GONE);
        showChrome(tv);
        refreshPlayback();
    }

    void reconnecting() {
        reconnecting = true;
        status.setVisibility(locked ? GONE : VISIBLE);
        refreshPlayback();
    }

    void error() {
        locked = false;
        reconnecting = false;
        hideChrome(true);
        removeCallbacks(hideUnlock);
        unlockChipVisibility(false);
        feedbackVisibility(false);
        buffering.setVisibility(GONE);
        status.setVisibility(GONE);
        failure.setVisibility(VISIBLE);
        if (remoteInput) retry.requestFocus();
    }

    private void alignBuffering() {
        // Replace the middle glyph without obscuring its touch/focus target.
        buffering.setTranslationX((safe.left - safe.right) / 2f);
        buffering.setTranslationY((safe.top - safe.bottom) / 2f + (visible ? centerShift : 0));
    }

    private void refreshPlayback() {
        if (player == null) return;
        boolean pause = player.getPlayWhenReady();
        toggle.setImageResource(pause ? R.drawable.wv_player_ic_pause : R.drawable.wv_player_ic_play);
        toggle.setContentDescription(pause ? "Pausar" : "Reproduzir");
        TooltipCompat.setTooltipText(toggle, pause ? "Pausar" : "Reproduzir");
        boolean loading = !locked && !reconnecting && !failure.isShown() &&
            pause && player.getPlaybackState() == Player.STATE_BUFFERING;
        boolean spinner = PlayerPresentationPolicy.showSpinner(loading, retainedFrame);
        buffering.setVisibility(spinner ? VISIBLE : GONE);
        toggle.setImageAlpha(spinner ? 0 : 255);
        alignBuffering();
        renderProgress();
    }

    private boolean seekable() {
        return !live && player != null && player.isCurrentMediaItemSeekable() && player.getDuration() > 0;
    }

    private void renderProgress() {
        if (player == null || dragging || !visible) return;
        if (live) {
            if (guideProgress != null && guideProgress.getVisibility() == VISIBLE)
                guideProgress.setProgress(LiveOverlayPolicy.progress(guideStart, guideEnd, System.currentTimeMillis()));
            return;
        }
        long pos = player.getCurrentPosition(), total = player.getDuration();
        seek.setEnabled(seekable());
        seek.setProgress(PlayerOverlayPolicy.percent(pos, total));
        seek.setSecondaryProgress(PlayerOverlayPolicy.percent(player.getBufferedPosition(), total));
        String elapsedText = PlayerOverlayPolicy.clock(pos), durationText = total > 0 ? PlayerOverlayPolicy.clock(total) : "";
        if (!TextUtils.equals(elapsed.getText(), elapsedText)) elapsed.setText(elapsedText);
        if (!TextUtils.equals(duration.getText(), durationText)) duration.setText(durationText);
    }

    private boolean canAutoHide() {
        return visible && player != null &&
            PlayerOverlayPolicy.canHide(player.isPlaying(), dragging, trackDialog != null, locked);
    }

    private void scheduleHide() {
        removeCallbacks(hide);
        if (canAutoHide()) postDelayed(hide, PlayerOverlayPolicy.CHROME_TIMEOUT_MS);
    }

    private void hideChrome(boolean instant) {
        visible = false;
        removeCallbacks(tick);
        removeCallbacks(hide);
        chrome.animate().cancel();
        if (instant) {
            chrome.setAlpha(0);
            chrome.setVisibility(INVISIBLE);
        } else {
            chrome.animate().alpha(0).setDuration(PlayerOverlayPolicy.CHROME_FADE_MS).withEndAction(() -> {
                if (!visible) chrome.setVisibility(INVISIBLE);
            }).start();
        }
        alignBuffering();
    }

    private void showChrome(boolean focus) {
        if (locked || player == null || failure.isShown()) return;
        boolean alreadyVisible = visible;
        visible = true;
        if (!alreadyVisible) {
            if (chrome.getVisibility() != VISIBLE) chrome.setAlpha(0);
            chrome.animate().cancel();
            chrome.setVisibility(VISIBLE);
            chrome.animate().alpha(1).setDuration(PlayerOverlayPolicy.CHROME_FADE_MS).start();
        }
        if (focus && remoteInput && (findFocus() == null || !alreadyVisible || unlock.hasFocus())) toggle.requestFocus();
        alignBuffering();
        renderProgress();
        removeCallbacks(tick);
        if (!live) postDelayed(tick, 500);
        scheduleHide();
    }

    private void lockScreen() {
        locked = true;
        dragging = false;
        hideChrome(true);
        refreshPlayback();
        status.setVisibility(GONE);
        removeCallbacks(hideFeedback);
        feedbackVisibility(false);
        removeCallbacks(hideUnlock);
        unlockChipVisibility(false);
    }

    private void unlockChipVisibility(boolean shown) { unlock.setVisibility(shown ? VISIBLE : GONE); }
    private void feedbackVisibility(boolean shown) { feedback.setVisibility(shown ? VISIBLE : GONE); }

    private void revealUnlock(boolean requestFocus) {
        unlockChipVisibility(true);
        if (requestFocus && remoteInput) unlock.requestFocus();
        removeCallbacks(hideUnlock);
        postDelayed(hideUnlock, PlayerOverlayPolicy.UNLOCK_TIMEOUT_MS);
    }

    private void unlockScreen() {
        locked = false;
        removeCallbacks(hideUnlock);
        unlockChipVisibility(false);
        refreshPlayback();
        status.setVisibility(reconnecting ? VISIBLE : GONE);
        showChrome(remoteInput);
    }

    private void flash(String text, int gravity, int delay) {
        if (locked) return;
        LayoutParams lp = new LayoutParams(-2, -2, Gravity.CENTER_VERTICAL | gravity);
        int margin = getWidth() / 5;
        lp.setMargins(safe.left + (gravity == Gravity.LEFT ? margin : 0), safe.top,
            safe.right + (gravity == Gravity.RIGHT ? margin : 0), safe.bottom);
        if (gravity == Gravity.CENTER_HORIZONTAL) {
            lp.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL;
            lp.topMargin = safe.top + dp(geometry.headerDp + 4);
        }
        feedback.setLayoutParams(lp);
        feedback.setText(text);
        feedbackVisibility(true);
        removeCallbacks(hideFeedback);
        postDelayed(hideFeedback, delay);
    }

    boolean dismiss() {
        if (locked) {
            revealUnlock(remoteInput);
            return true;
        }
        if (!visible || !tv) return false;
        hideChrome(false);
        return true;
    }

    private void skip(int direction, boolean reveal) {
        if (!seekable() || locked) return;
        player.seekTo(PlaybackPolicy.seek(player.getCurrentPosition(), player.getDuration(), direction));
        renderProgress();
        if (reveal) showChrome(remoteInput);
        else scheduleHide();
    }

    private void togglePlay() {
        if (player == null || locked) return;
        player.setPlayWhenReady(!player.getPlayWhenReady());
        showChrome(remoteInput);
        refreshPlayback();
    }

    boolean handle(KeyEvent e) {
        int code = e.getKeyCode();
        if (e.getAction() == KeyEvent.ACTION_UP && code == swallowedKey) {
            swallowedKey = 0;
            return true;
        }
        if (e.getAction() != KeyEvent.ACTION_DOWN || player == null) return false;
        boolean arrow = code >= KeyEvent.KEYCODE_DPAD_UP && code <= KeyEvent.KEYCODE_DPAD_RIGHT;
        boolean ok = code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_ENTER ||
            code == KeyEvent.KEYCODE_NUMPAD_ENTER;
        if (arrow || ok || code == KeyEvent.KEYCODE_TAB) {
            remoteInput = true;
            repaintFocused();
        }
        if (failure.isShown()) {
            if ((arrow || ok) && !retry.hasFocus() && findFocus() == null) retry.requestFocus();
            return false;
        }
        if (locked) {
            if (arrow || ok) {
                if (!unlock.isShown()) {
                    revealUnlock(true);
                    swallowedKey = code;
                    return true;
                }
                revealUnlock(true);
            }
            return false;
        }
        if (code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE || code == KeyEvent.KEYCODE_MEDIA_PLAY ||
                code == KeyEvent.KEYCODE_MEDIA_PAUSE) {
            if (code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE) togglePlay();
            else {
                player.setPlayWhenReady(code == KeyEvent.KEYCODE_MEDIA_PLAY);
                showChrome(remoteInput);
            }
            swallowedKey = code;
            return true;
        }
        boolean side = code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT;
        if (side && (!visible || seek.hasFocus()) && seekable()) {
            skip(code == KeyEvent.KEYCODE_DPAD_LEFT ? -1 : 1, true);
            swallowedKey = code;
            return true;
        }
        if (!visible && (arrow || ok || code == KeyEvent.KEYCODE_TAB)) {
            showChrome(true);
            swallowedKey = code;
            return true;
        }
        if (visible && (arrow || ok) && findFocus() == null) {
            toggle.requestFocus();
            swallowedKey = code;
            return true;
        }
        scheduleHide();
        return false;
    }

    private ArrayList<TrackSelectionOverride> options(Tracks tracks, int type) {
        ArrayList<TrackSelectionOverride> choices = new ArrayList<>();
        for (Tracks.Group group : tracks.getGroups()) {
            if (group.getType() != type) continue;
            for (int i = 0; i < group.length; i++) if (group.isTrackSupported(i))
                choices.add(new TrackSelectionOverride(group.getMediaTrackGroup(), i));
        }
        return choices;
    }

    void tracks(Tracks tracks) {
        hasAudio = options(tracks, C.TRACK_TYPE_AUDIO).size() > 1;
        hasText = !options(tracks, C.TRACK_TYPE_TEXT).isEmpty();
        boolean hadFocus = tracksButton.hasFocus();
        showTracks(!liveActions && (hasAudio || hasText));
        if (hadFocus && tracksButton.getVisibility() == GONE && remoteInput) lock.requestFocus();
    }

    private AlertDialog.Builder panelBuilder() {
        return new AlertDialog.Builder(new ContextThemeWrapper(getContext(), androidx.appcompat.R.style.ThemeOverlay_AppCompat_Dark));
    }

    private void showTrackPanel(AlertDialog dialog) {
        removeCallbacks(hide);
        trackDialog = dialog;
        dialog.setOnDismissListener(d -> {
            if (trackDialog != dialog) return;
            trackDialog = null;
            showChrome(false);
        });
        dialog.show();
    }

    private void showReadablePanel(String title, String message, String action, Runnable run) {
        ScrollView scroll = new ScrollView(getContext());
        scroll.setFillViewport(true);
        LinearLayout content = new LinearLayout(getContext());
        content.setOrientation(LinearLayout.VERTICAL);
        content.setBackgroundColor(0xff130e1e);
        scroll.setBackgroundColor(0xff130e1e);
        scroll.addView(content, new ScrollView.LayoutParams(-1, -2));

        TextView heading = label(title);
        heading.setTextSize(24);
        heading.setTypeface(null, Typeface.BOLD);
        content.addView(heading, new LinearLayout.LayoutParams(-1, -2));
        TextView body = label(message);
        body.setTextSize(16);
        body.setPadding(0, dp(12), 0, dp(16));
        content.addView(body, new LinearLayout.LayoutParams(-1, -2));

        AlertDialog dialog = panelBuilder().setView(scroll, 0, 0, 0, 0).create();
        if (action != null && run != null) {
            Button more = textButton(content, action, () -> {
                dialog.dismiss();
                run.run();
            });
            more.setMinHeight(dp(48));
        }
        Button close = textButton(content, "Fechar", dialog::dismiss);
        close.setMinHeight(dp(48));

        ViewCompat.setOnApplyWindowInsetsListener(scroll, (v, insets) -> {
            Insets edge = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            int safeWidth = PlayerPresentationPolicy.safeSpan(getWidth(), edge.left, edge.right);
            int horizontal = safeWidth > 0 ? Math.min(dp(tv ? 36 : 20), safeWidth / 12) : dp(16);
            content.setPadding(edge.left + horizontal, edge.top + dp(16),
                edge.right + horizontal, edge.bottom + dp(16));
            return insets;
        });
        showTrackPanel(dialog);
        Window window = dialog.getWindow();
        if (window != null) {
            WindowCompat.setDecorFitsSystemWindows(window, false);
            window.setBackgroundDrawable(new ColorDrawable(0xff130e1e));
            window.setLayout(-1, -1);
            if (android.os.Build.VERSION.SDK_INT >= 28) {
                var attributes = window.getAttributes();
                attributes.layoutInDisplayCutoutMode =
                    android.view.WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
                window.setAttributes(attributes);
            }
            WindowCompat.getInsetsController(window, window.getDecorView())
                .hide(WindowInsetsCompat.Type.systemBars());
        }
        ViewCompat.requestApplyInsets(scroll);
        if (remoteInput || tv) close.requestFocus();
    }

    private void chooseTracks() {
        if (player == null || locked) return;
        if (hasAudio && hasText) showTrackPanel(panelBuilder().setTitle("Áudio / Legendas")
            .setItems(new String[]{"Áudio", "Legendas"}, (d, i) -> choose(i == 0 ? C.TRACK_TYPE_AUDIO : C.TRACK_TYPE_TEXT)).create());
        else if (hasAudio || hasText) choose(hasAudio ? C.TRACK_TYPE_AUDIO : C.TRACK_TYPE_TEXT);
    }

    private void choose(int type) {
        if (player == null) return;
        var choices = options(player.getCurrentTracks(), type);
        boolean text = type == C.TRACK_TYPE_TEXT;
        ArrayList<String> labels = new ArrayList<>();
        labels.add(text ? "Desativadas" : "Automático");
        for (var choice : choices) {
            Format f = choice.mediaTrackGroup.getFormat(choice.trackIndices.get(0));
            String name = f.label != null ? f.label : f.language;
            labels.add(labels.size() + " · " + (name == null ? "Faixa" : name));
        }
        showTrackPanel(panelBuilder().setTitle(text ? "Legendas" : "Áudio")
            .setItems(labels.toArray(new String[0]), (d, index) -> {
                if (player == null) return;
                var params = player.getTrackSelectionParameters().buildUpon()
                    .clearOverridesOfType(type).setTrackTypeDisabled(type, text && index == 0);
                if (index > 0) params.setOverrideForType(choices.get(index - 1));
                player.setTrackSelectionParameters(params.build());
            }).create());
    }
}
