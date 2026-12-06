class ExamSecurity {
    constructor() {
        const ua = navigator.userAgent || '';
        this.isIOS = (
            /iPhone|iPad|iPod/i.test(ua) ||
            (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
        );
        this.isMobileTouch = (
            this.isIOS ||
            (window.matchMedia && window.matchMedia('(pointer: coarse)').matches) ||
            /Android|webOS|BlackBerry|IEMobile|Opera Mini/i.test(ua)
        );
        this.warningCount = 0;
        this.maxWarnings = 3;
        this.awayLimitMs = this.isMobileTouch ? 2500 : 5000;
        this.isExamActive = false;
        this.isSeniorLocked = false;
        this.lastViolationAt = 0;
        this.violationCooldownMs = 800;
        this.hiddenAt = null;
        this.focusLostSince = null;
        this.awayTimer = null;
        this.heartbeatTimer = null;
        this.lastTickAt = Date.now();
        this.wakeLock = null;
        this.overlayEl = null;
        this.setupEventListeners();
    }

    setupEventListeners() {
        document.addEventListener('fullscreenchange', () => this.handleFullscreenChange());
        document.addEventListener('webkitfullscreenchange', () => this.handleFullscreenChange());
        document.addEventListener('mozfullscreenchange', () => this.handleFullscreenChange());
        document.addEventListener('MSFullscreenChange', () => this.handleFullscreenChange());

        document.addEventListener('visibilitychange', () => this.handleVisibilityChange());
        document.addEventListener('freeze', () => this.handleAppSwitchImmediate('App suspended or switched'));
        window.addEventListener('blur', () => this.handleWindowBlur());
        window.addEventListener('focus', () => this.handleReturnToQuiz());
        window.addEventListener('pagehide', () => this.handleAppSwitchImmediate('Switched away from quiz app'));
        window.addEventListener('resize', () => this.handleMobileSplitScreen());
        if (window.visualViewport) {
            window.visualViewport.addEventListener('resize', () => this.handleMobileSplitScreen());
        }

        window.addEventListener('popstate', () => {
            if (this.isExamActive) {
                history.pushState({ quizLocked: true }, '', window.location.href);
                this.handleSecurityViolation('Back navigation is locked until submission');
            }
        });

        document.addEventListener('keydown', (e) => this.handleKeydown(e), true);
        document.addEventListener('keypress', (e) => this.blockAnyKey(e), true);
        document.addEventListener('keyup', (e) => this.handleSystemKeyUp(e), true);

        document.addEventListener('contextmenu', (e) => {
            e.preventDefault();
            return false;
        });

        ['copy', 'paste', 'cut', 'dragstart', 'drop', 'selectstart'].forEach((evt) => {
            document.addEventListener(evt, (e) => {
                if (this.isExamActive) {
                    e.preventDefault();
                    return false;
                }
            });
        });
    }

    setPrivacyBlur(active) {
        const container = document.querySelector('.exam-container');
        if (!container) return;
        if (active) {
            container.style.filter = 'blur(24px)';
            container.style.opacity = '0.04';
            container.style.pointerEvents = 'none';
        } else {
            container.style.filter = '';
            container.style.opacity = '';
            container.style.pointerEvents = '';
        }
    }

    startExam() {
        if (this.isExamActive) return;
        this.isExamActive = true;
        this.warningCount = 0;
        this.lastViolationAt = 0;
        this.hiddenAt = null;
        this.focusLostSince = null;
        this.lastTickAt = Date.now();
        this.updateStrikeBadge();
        try {
            history.pushState({ quizLocked: true }, '', window.location.href);
        } catch (e) {
            // Ignore history restrictions
        }
        this.requestWakeLock();
        this.startHeartbeat();
        this.enterFullscreen();
    }

    endExam() {
        this.isExamActive = false;
        this.hiddenAt = null;
        this.focusLostSince = null;
        if (this.awayTimer) {
            clearTimeout(this.awayTimer);
            this.awayTimer = null;
        }
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
        }
        this.releaseWakeLock();
        this.hideLockOverlay();
        this.setPrivacyBlur(false);
        this.exitFullscreen();
    }

    async requestWakeLock() {
        try {
            if ('wakeLock' in navigator && navigator.wakeLock) {
                this.wakeLock = await navigator.wakeLock.request('screen');
            }
        } catch (err) {
            // Wake lock unsupported or denied
        }
    }

    releaseWakeLock() {
        try {
            if (this.wakeLock) {
                this.wakeLock.release().catch(() => {});
                this.wakeLock = null;
            }
        } catch (err) {
            // Ignore
        }
    }

    startHeartbeat() {
        if (this.heartbeatTimer) clearInterval(this.heartbeatTimer);
        this.lastTickAt = Date.now();
        const intervalMs = this.isMobileTouch ? 250 : 1000;
        const freezeThresholdMs = this.isMobileTouch ? 1400 : 2500;

        this.heartbeatTimer = setInterval(() => {
            if (!this.isExamActive || this.isSeniorLocked) return;
            const now = Date.now();
            const gap = now - this.lastTickAt;
            this.lastTickAt = now;

            if (gap >= this.awayLimitMs) {
                this.warningCount = this.maxWarnings;
                this.updateStrikeBadge();
                this.reportViolationToServer(`Left quiz app for ${Math.max(1, Math.round(gap / 1000))}s — auto-submitted`);
                this.hideLockOverlay();
                this.submitExamAutomatically();
                return;
            } else if (gap >= freezeThresholdMs) {
                this.handleAppBackgrounded('Quiz app backgrounded or frozen');
                return;
            }

            // Detect iOS App Switcher, Control Center, Notification Center, or Spotlight overlay
            const focusLost = document.hidden || (typeof document.hasFocus === 'function' && !document.hasFocus());
            if (focusLost) {
                this.setPrivacyBlur(true);
                if (!this.focusLostSince) {
                    this.focusLostSince = now;
                    this.handleAppBackgrounded('App Switcher or system overlay detected');
                } else if (now - this.focusLostSince >= this.awayLimitMs) {
                    this.warningCount = this.maxWarnings;
                    this.updateStrikeBadge();
                    this.reportViolationToServer('Remained outside quiz focus — auto-submitted');
                    this.hideLockOverlay();
                    this.submitExamAutomatically();
                }
            } else {
                this.focusLostSince = null;
            }
        }, intervalMs);
    }

    lockSystemKeys() {
        if (navigator.keyboard && typeof navigator.keyboard.lock === 'function') {
            navigator.keyboard.lock([
                'MetaLeft', 'MetaRight', 'OSLeft', 'OSRight',
                'AltLeft', 'AltRight', 'ControlLeft', 'ControlRight',
                'Tab', 'Escape', 'ContextMenu'
            ]).catch(() => {});
        }
    }

    unlockSystemKeys() {
        if (navigator.keyboard && typeof navigator.keyboard.unlock === 'function') {
            try {
                navigator.keyboard.unlock();
            } catch (err) {
                // Ignore
            }
        }
    }

    enterFullscreen() {
        if (!document.fullscreenEnabled && !document.webkitFullscreenEnabled) return;
        const element = document.documentElement;
        try {
            let req = null;
            if (element.requestFullscreen) {
                req = element.requestFullscreen();
            } else if (element.webkitRequestFullscreen) {
                req = element.webkitRequestFullscreen();
            } else if (element.mozRequestFullScreen) {
                req = element.mozRequestFullScreen();
            } else if (element.msRequestFullscreen) {
                req = element.msRequestFullscreen();
            }
            if (req && typeof req.then === 'function') {
                req.then(() => this.lockSystemKeys()).catch(() => {});
            } else {
                this.lockSystemKeys();
            }
        } catch (err) {
            // Ignore gesture requirement until next tap
        }
    }

    exitFullscreen() {
        this.unlockSystemKeys();
        try {
            if (document.fullscreenElement || document.webkitFullscreenElement) {
                if (document.exitFullscreen) {
                    Promise.resolve(document.exitFullscreen()).catch(() => {});
                } else if (document.webkitExitFullscreen) {
                    document.webkitExitFullscreen();
                }
            }
        } catch (err) {
            // Ignore
        }
    }

    handleFullscreenChange() {
        if (
            this.isExamActive &&
            !this.isSeniorLocked &&
            !document.fullscreenElement &&
            !document.webkitFullscreenElement &&
            !document.mozFullScreenElement &&
            !document.msFullscreenElement
        ) {
            this.handleSecurityViolation('Fullscreen mode exited');
        }
    }

    handleAppSwitchImmediate(reason) {
        if (!this.isExamActive || this.isSeniorLocked) return;
        this.setPrivacyBlur(true);
        if (this.isMobileTouch) {
            this.warningCount = this.maxWarnings;
            this.updateStrikeBadge();
            this.reportViolationToServer(`${reason || 'App switch detected on mobile'} — instant auto-submit`);
            this.hideLockOverlay();
            this.submitExamAutomatically();
            return;
        }
        this.handleAppBackgrounded(reason);
    }

    handleAppBackgrounded(reason) {
        if (!this.isExamActive || this.isSeniorLocked) return;
        this.setPrivacyBlur(true);
        if (!this.hiddenAt) {
            this.hiddenAt = Date.now();
        }
        if (!this.awayTimer) {
            this.awayTimer = setTimeout(() => {
                this.awayTimer = null;
                if (this.isExamActive && (document.hidden || (typeof document.hasFocus === 'function' && !document.hasFocus()))) {
                    this.warningCount = this.maxWarnings;
                    this.updateStrikeBadge();
                    this.reportViolationToServer(`Stayed in another app over ${Math.round(this.awayLimitMs / 1000)}s — auto-submitted`);
                    this.hideLockOverlay();
                    this.submitExamAutomatically();
                }
            }, this.awayLimitMs);
        }
        this.handleSecurityViolation(reason || 'Switched away from quiz app');
    }

    handleReturnToQuiz() {
        if (!this.isExamActive || this.isSeniorLocked) return;
        this.focusLostSince = null;
        if (this.awayTimer) {
            clearTimeout(this.awayTimer);
            this.awayTimer = null;
        }
        if (this.hiddenAt) {
            const awayMs = Date.now() - this.hiddenAt;
            this.hiddenAt = null;
            if (awayMs >= this.awayLimitMs) {
                this.warningCount = this.maxWarnings;
                this.updateStrikeBadge();
                this.reportViolationToServer(`Left quiz app for ${Math.max(1, Math.round(awayMs / 1000))}s — auto-submitted`);
                this.hideLockOverlay();
                this.submitExamAutomatically();
                return;
            }
        }
        this.requestWakeLock();
    }

    handleMobileSplitScreen() {
        if (!this.isExamActive || !this.isMobileTouch) return;
        if (window.screen && window.screen.height && window.screen.width) {
            const viewH = window.visualViewport ? window.visualViewport.height : window.innerHeight;
            const viewW = window.visualViewport ? window.visualViewport.width : window.innerWidth;
            const heightRatio = viewH / window.screen.height;
            const widthRatio = viewW / window.screen.width;
            if (heightRatio < 0.5 || widthRatio < 0.65) {
                this.setPrivacyBlur(true);
                this.handleSecurityViolation('Split-screen or floating window detected');
            }
        }
    }

    handleVisibilityChange() {
        if (!this.isExamActive || this.isSeniorLocked) return;
        if (document.hidden) {
            this.handleAppSwitchImmediate('Tab or app switch detected');
        } else {
            this.handleReturnToQuiz();
        }
    }

    handleWindowBlur() {
        if (this.isExamActive && !this.isSeniorLocked) {
            this.setPrivacyBlur(true);
            this.handleAppBackgrounded('Switched away from quiz window');
        }
    }

    isWindowsOrSystemKey(e) {
        const key = e.key || '';
        const code = e.code || '';
        return (
            key === 'Meta' ||
            key === 'OS' ||
            key === 'Win' ||
            key === 'Windows' ||
            key === 'ContextMenu' ||
            code === 'MetaLeft' ||
            code === 'MetaRight' ||
            code === 'OSLeft' ||
            code === 'OSRight' ||
            code === 'ContextMenu' ||
            e.keyCode === 91 ||
            e.keyCode === 92 ||
            e.keyCode === 93 ||
            e.metaKey
        );
    }

    blockAnyKey(e) {
        if (!this.isExamActive) return;
        if (this.isSeniorLocked && e.target && e.target.id === 'seniorPinInput') return;
        e.preventDefault();
        e.stopPropagation();
        return false;
    }

    handleSystemKeyUp(e) {
        if (!this.isExamActive) return;
        if (this.isSeniorLocked && e.target && e.target.id === 'seniorPinInput') return;
        e.preventDefault();
        e.stopPropagation();
        if (this.isWindowsOrSystemKey(e) || e.key === 'Alt' || e.key === 'Tab' || e.key === 'Escape') {
            this.handleSecurityViolation('Keyboard / system key blocked — use cursor only');
        }
        return false;
    }

    handleKeydown(e) {
        if (!this.isExamActive) return;
        if (this.isSeniorLocked && e.target && e.target.id === 'seniorPinInput') return;

        // Cursor/touch-only mode: block every keyboard input on the quiz page
        e.preventDefault();
        e.stopPropagation();

        const key = (e.key || '').toLowerCase();
        const isFunctionKey = /^f([1-9]|1[0-2])$/i.test(e.key || '') || (e.keyCode >= 112 && e.keyCode <= 123);
        const isSystemOrSwitchKey =
            this.isWindowsOrSystemKey(e) ||
            e.ctrlKey ||
            e.metaKey ||
            e.altKey ||
            isFunctionKey ||
            ['alt', 'control', 'tab', 'escape', 'printscreen', 'contextmenu'].includes(key);

        if (isSystemOrSwitchKey) {
            if (e.key === 'Escape') {
                this.enterFullscreen();
            }
            this.handleSecurityViolation('Keyboard / system key blocked — use cursor only');
        }
        return false;
    }

    reportViolationToServer(message) {
        try {
            const studentInfo = typeof window.getStudentInfo === 'function'
                ? window.getStudentInfo()
                : {
                    name: sessionStorage.getItem('name') || '',
                    studentClass: sessionStorage.getItem('studentClass') || '',
                    augsId: sessionStorage.getItem('augsId') || '',
                    section: sessionStorage.getItem('section') || '',
                    deviceType: sessionStorage.getItem('deviceType') || '',
                    deviceDetail: sessionStorage.getItem('deviceDetail') || ''
                };

            const payload = JSON.stringify({
                reason: message,
                warningCount: this.warningCount,
                studentInfo: studentInfo,
                deviceType: studentInfo.deviceType || '',
                deviceDetail: studentInfo.deviceDetail || ''
            });

            if (navigator.sendBeacon) {
                const blob = new Blob([payload], { type: 'application/json' });
                if (navigator.sendBeacon("https://hdajljrpnnxiopflrmkd.supabase.co/functions/v1/talentia-api" + '/report-violation', blob)) {
                    return;
                }
            }

            fetch("https://hdajljrpnnxiopflrmkd.supabase.co/functions/v1/talentia-api" + '/report-violation', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                keepalive: true,
                body: payload
            }).catch(() => {});
        } catch (err) {
            // Ignore reporting errors
        }
    }

    updateStrikeBadge() {
        const badge = document.getElementById('strikeCounterBadge');
        if (!badge) return;
        badge.textContent = `Strikes: ${this.warningCount}/${this.maxWarnings}`;
        badge.classList.toggle('has-strikes', this.warningCount > 0);
    }

    handleSecurityViolation(message) {
        if (!this.isExamActive || this.isSeniorLocked) return;

        const now = Date.now();
        if (now - this.lastViolationAt < this.violationCooldownMs) {
            return;
        }
        this.lastViolationAt = now;
        this.warningCount += 1;
        this.updateStrikeBadge();

        this.reportViolationToServer(message);

        if (this.warningCount >= this.maxWarnings) {
            this.hideLockOverlay();
            this.submitExamAutomatically();
            return;
        }

        this.showLockOverlay(message);
    }

    ensureOverlay() {
        if (this.overlayEl) return this.overlayEl;

        const overlay = document.createElement('div');
        overlay.id = 'securityLockModal';
        overlay.style.cssText = `
            position: fixed;
            inset: 0;
            background: rgba(8, 8, 10, 0.92);
            backdrop-filter: blur(10px);
            z-index: 10000;
            display: none;
            align-items: center;
            justify-content: center;
            padding: 20px;
            font-family: 'DM Sans', -apple-system, sans-serif;
        `;

        overlay.innerHTML = `
            <div style="
                background: #0d0d11;
                border: 1px solid rgba(225, 29, 42, 0.48);
                border-radius: 14px;
                padding: 26px 24px;
                max-width: 420px;
                width: 100%;
                text-align: center;
                box-shadow: 0 24px 60px rgba(0, 0, 0, 0.78), 0 0 32px rgba(225, 29, 42, 0.16);
                color: #ffffff;
            ">
                <div id="secStrikeTag" style="
                    display: inline-block;
                    font-family: 'JetBrains Mono', monospace;
                    font-size: 0.72rem;
                    font-weight: 700;
                    letter-spacing: 0.08em;
                    text-transform: uppercase;
                    color: #ff2e3b;
                    background: rgba(225, 29, 42, 0.14);
                    border: 1px solid rgba(225, 29, 42, 0.38);
                    padding: 4px 10px;
                    border-radius: 6px;
                    margin-bottom: 12px;
                "></div>
                <h3 style="font-size: 1.2rem; font-weight: 600; margin-bottom: 8px;">Quiz Focus Required</h3>
                <p id="secViolationMsg" style="font-size: 0.9rem; color: #b4b4be; line-height: 1.5; margin-bottom: 18px;"></p>
                <button id="secResumeBtn" type="button" style="
                    width: 100%;
                    min-height: 46px;
                    border: none;
                    border-radius: 8px;
                    background: linear-gradient(135deg, #ff2e3b 0%, #c81020 100%);
                    color: #ffffff;
                    font-family: inherit;
                    font-size: 0.94rem;
                    font-weight: 700;
                    cursor: pointer;
                ">Return to Quiz &rarr;</button>
            </div>
        `;

        document.body.appendChild(overlay);
        overlay.querySelector('#secResumeBtn').addEventListener('click', () => {
            this.setPrivacyBlur(false);
            this.hideLockOverlay();
            this.enterFullscreen();
        });

        this.overlayEl = overlay;
        return overlay;
    }

    showLockOverlay(message) {
        this.setPrivacyBlur(true);
        const overlay = this.ensureOverlay();
        const remaining = Math.max(0, this.maxWarnings - this.warningCount);
        overlay.querySelector('#secStrikeTag').textContent = `Warning ${this.warningCount} of ${this.maxWarnings}`;
        const iosNote = this.isIOS
            ? ' (iOS Note: Questions stay blurred across App Switcher. Tip: Triple-click side button to enable Guided Access so you stay locked in the quiz.)'
            : '';
        overlay.querySelector('#secViolationMsg').textContent =
            `${message}. Leaving the quiz screen is prohibited (${remaining} ${remaining === 1 ? 'warning' : 'warnings'} left before auto-submit).${iosNote}`;
        overlay.style.display = 'flex';
    }

    hideLockOverlay() {
        this.focusLostSince = null;
        if (this.overlayEl) {
            this.overlayEl.style.display = 'none';
        }
    }

    ensureSeniorModal() {
        if (this.seniorModalEl) return this.seniorModalEl;

        const modal = document.createElement('div');
        modal.id = 'seniorLockModal';
        modal.style.cssText = `
            position: fixed;
            inset: 0;
            background: rgba(5, 5, 7, 0.94);
            backdrop-filter: blur(14px);
            -webkit-backdrop-filter: blur(14px);
            z-index: 10050;
            display: none;
            align-items: center;
            justify-content: center;
            padding: 16px;
            overflow-y: auto;
            font-family: 'DM Sans', -apple-system, sans-serif;
        `;

        const digits = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'CLR', '0', 'DEL'];
        modal.innerHTML = `
            <div style="
                background: #0d0d11;
                border: 1px solid rgba(225, 29, 42, 0.55);
                border-radius: 16px;
                padding: 24px 22px;
                max-width: 410px;
                width: 100%;
                text-align: center;
                box-shadow: 0 28px 72px rgba(0, 0, 0, 0.85), 0 0 40px rgba(225, 29, 42, 0.2);
                color: #ffffff;
            ">
                <div style="
                    display: inline-block;
                    font-family: 'JetBrains Mono', monospace;
                    font-size: 0.7rem;
                    font-weight: 700;
                    letter-spacing: 0.08em;
                    text-transform: uppercase;
                    color: #ff2e3b;
                    background: rgba(225, 29, 42, 0.14);
                    border: 1px solid rgba(225, 29, 42, 0.4);
                    padding: 4px 10px;
                    border-radius: 999px;
                    margin-bottom: 10px;
                ">[ Session Frozen · Max Strikes ]</div>
                <h3 style="font-size: 1.24rem; font-weight: 700; margin-bottom: 6px;">Quiz Paused — Call Senior</h3>
                <p id="seniorLockReason" style="font-size: 0.85rem; color: #b4b4be; line-height: 1.48; margin-bottom: 16px;"></p>

                <button id="callSeniorToggleBtn" type="button" style="
                    width: 100%;
                    min-height: 46px;
                    border: none;
                    border-radius: 10px;
                    background: linear-gradient(135deg, #ff2e3b 0%, #c81020 100%);
                    color: #ffffff;
                    font-family: inherit;
                    font-size: 0.94rem;
                    font-weight: 700;
                    cursor: pointer;
                    box-shadow: 0 10px 24px rgba(225, 29, 42, 0.35);
                ">Call Senior / Enter Passcode &rarr;</button>

                <div id="seniorUnlockPanel" style="display: none; margin-top: 14px; text-align: left;">
                    <label for="seniorPinInput" style="
                        display: block;
                        font-family: 'JetBrains Mono', monospace;
                        font-size: 0.72rem;
                        text-transform: uppercase;
                        letter-spacing: 0.06em;
                        color: #b4b4be;
                        margin-bottom: 6px;
                    ">Senior Unlock Passcode</label>
                    <input id="seniorPinInput" type="password" inputmode="numeric" maxlength="12" placeholder="Enter passcode" style="
                        width: 100%;
                        padding: 10px 12px;
                        border-radius: 9px;
                        border: 1px solid rgba(255, 255, 255, 0.2);
                        background: #09090c;
                        color: #ffffff;
                        font-family: 'JetBrains Mono', monospace;
                        font-size: 1.05rem;
                        letter-spacing: 0.18em;
                        text-align: center;
                        margin-bottom: 10px;
                        outline: none;
                    ">
                    <div id="seniorKeypad" style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-bottom: 10px;">
                        ${digits.map(d => `
                            <button type="button" data-pin-key="${d}" style="
                                min-height: 40px;
                                border-radius: 8px;
                                border: 1px solid rgba(255, 255, 255, 0.12);
                                background: #15151b;
                                color: ${d === 'CLR' || d === 'DEL' ? '#ff2e3b' : '#ffffff'};
                                font-family: 'JetBrains Mono', monospace;
                                font-size: 0.88rem;
                                font-weight: 700;
                                cursor: pointer;
                                touch-action: manipulation;
                            ">${d}</button>
                        `).join('')}
                    </div>
                    <div id="seniorPinError" style="font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; color: #fca5a5; min-height: 18px; margin-bottom: 8px; text-align: center;"></div>
                    <button id="seniorVerifyBtn" type="button" style="
                        width: 100%;
                        min-height: 46px;
                        border: none;
                        border-radius: 9px;
                        background: linear-gradient(135deg, #ff2e3b 0%, #c81020 100%);
                        color: #ffffff;
                        font-family: inherit;
                        font-size: 0.94rem;
                        font-weight: 700;
                        cursor: pointer;
                    ">Verify &amp; Resume Quiz &rarr;</button>
                </div>

                <button id="restartQuizLockBtn" type="button" style="
                    width: 100%;
                    min-height: 44px;
                    margin-top: 10px;
                    border: 1px solid rgba(255, 255, 255, 0.18);
                    border-radius: 10px;
                    background: rgba(255, 255, 255, 0.04);
                    color: #d4d4dc;
                    font-family: inherit;
                    font-size: 0.9rem;
                    font-weight: 600;
                    cursor: pointer;
                    touch-action: manipulation;
                ">Restart Quiz</button>
            </div>
        `;

        document.body.appendChild(modal);

        const callBtn = modal.querySelector('#callSeniorToggleBtn');
        const panel = modal.querySelector('#seniorUnlockPanel');
        const pinInput = modal.querySelector('#seniorPinInput');
        const pinErr = modal.querySelector('#seniorPinError');
        const verifyBtn = modal.querySelector('#seniorVerifyBtn');
        const restartBtn = modal.querySelector('#restartQuizLockBtn');

        restartBtn.addEventListener('click', () => {
            this.isExamActive = false;
            this.isSeniorLocked = false;
            if (typeof window.restartQuizFromLock === 'function') {
                window.restartQuizFromLock();
            } else {
                window.location.reload();
            }
        });

        callBtn.addEventListener('click', () => {
            callBtn.style.display = 'none';
            panel.style.display = 'block';
            pinErr.textContent = '';
            pinInput.value = '';
            pinInput.focus();
        });

        modal.querySelectorAll('[data-pin-key]').forEach(btn => {
            btn.addEventListener('click', () => {
                const k = btn.getAttribute('data-pin-key');
                pinErr.textContent = '';
                if (k === 'CLR') {
                    pinInput.value = '';
                } else if (k === 'DEL') {
                    pinInput.value = pinInput.value.slice(0, -1);
                } else if (pinInput.value.length < 12) {
                    pinInput.value += k;
                }
            });
        });

        verifyBtn.addEventListener('click', async () => {
            const passcode = pinInput.value.trim();
            if (!passcode) {
                pinErr.textContent = 'Please enter senior passcode.';
                return;
            }
            verifyBtn.disabled = true;
            verifyBtn.textContent = 'Verifying...';
            pinErr.textContent = '';
            try {
                const studentId = typeof window.getStudentInfo === 'function'
                    ? (window.getStudentInfo().studentId || sessionStorage.getItem('studentId') || '')
                    : (sessionStorage.getItem('studentId') || '');
                const resp = await fetch("https://hdajljrpnnxiopflrmkd.supabase.co/functions/v1/talentia-api" + '/verify-senior-passcode', {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ passcode, studentId })
                });
                const res = await resp.json().catch(() => ({}));
                if (!resp.ok || !res.success) {
                    pinErr.textContent = res.error || 'Incorrect senior passcode.';
                    verifyBtn.disabled = false;
                    verifyBtn.innerHTML = 'Verify &amp; Resume Quiz &rarr;';
                    return;
                }
                this.resetAfterSeniorUnlock();
            } catch (err) {
                pinErr.textContent = 'Network error. Please try again.';
            } finally {
                verifyBtn.disabled = false;
                verifyBtn.innerHTML = 'Verify &amp; Resume Quiz &rarr;';
            }
        });

        this.seniorModalEl = modal;
        return modal;
    }

    triggerSeniorLock(reason) {
        if (!this.isExamActive || this.isSeniorLocked) return;
        this.isSeniorLocked = true;
        this.warningCount = this.maxWarnings;
        this.updateStrikeBadge();
        this.hiddenAt = null;
        this.focusLostSince = null;
        if (this.awayTimer) {
            clearTimeout(this.awayTimer);
            this.awayTimer = null;
        }
        this.setPrivacyBlur(true);
        this.hideLockOverlay();

        if (typeof window.pauseQuizForSeniorLock === 'function') {
            window.pauseQuizForSeniorLock();
        }

        const modal = this.ensureSeniorModal();
        modal.querySelector('#seniorLockReason').textContent =
            `${reason || 'Maximum security strikes reached'}. Your answers and timer are paused. Call a senior coordinator to unlock and continue.`;
        modal.querySelector('#callSeniorToggleBtn').style.display = 'block';
        modal.querySelector('#seniorUnlockPanel').style.display = 'none';
        modal.querySelector('#seniorPinInput').value = '';
        modal.querySelector('#seniorPinError').textContent = '';
        modal.style.display = 'flex';
    }

    resetAfterSeniorUnlock() {
        this.isSeniorLocked = false;
        this.warningCount = 0;
        this.lastViolationAt = Date.now();
        this.hiddenAt = null;
        this.focusLostSince = null;
        this.lastTickAt = Date.now();
        this.updateStrikeBadge();
        if (this.seniorModalEl) {
            this.seniorModalEl.style.display = 'none';
        }
        this.setPrivacyBlur(false);
        this.enterFullscreen();
        this.requestWakeLock();
        if (typeof window.resumeQuizAfterSeniorUnlock === 'function') {
            window.resumeQuizAfterSeniorUnlock();
        }
    }

    submitExamAutomatically(reason) {
        this.triggerSeniorLock(reason || 'Maximum security strikes reached');
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
        if (!window.examSecurity) {
            window.examSecurity = new ExamSecurity();
        }
    });
} else {
    window.examSecurity = new ExamSecurity();
}
