import React from 'react';
import { Plus, ArrowUp, Keyboard, X } from 'lucide-react';
import { PresetRecipesMenu } from './PresetRecipesMenu';

interface PillTextInputBarProps {
  isOpen: boolean;
  inputMessage: string;
  setInputMessage: (val: string) => void;
  showAddMenu: boolean;
  setShowAddMenu: React.Dispatch<React.SetStateAction<boolean>>;
  onOpenTextInput: () => void;
  onCloseTextInput: () => void;
  onSend: (goal?: string) => void;
  onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => void;
  textInputRef: React.RefObject<HTMLInputElement | null>;
  plusButtonRef: React.RefObject<HTMLButtonElement | null>;
  addMenuRef: React.RefObject<HTMLDivElement | null>;
}

export const PillTextInputBar: React.FC<PillTextInputBarProps> = ({
  isOpen,
  inputMessage,
  setInputMessage,
  showAddMenu,
  setShowAddMenu,
  onOpenTextInput,
  onCloseTextInput,
  onSend,
  onKeyDown,
  textInputRef,
  plusButtonRef,
  addMenuRef,
}) => {
  return (
    <div className="absolute bottom-6 right-6 z-40 flex flex-col items-end pointer-events-none">
      {/* Plus (+) Quick Preset Recipes Menu above bottom-right popup */}
      {isOpen && (
        <div className="w-[340px] sm:w-[420px] relative mb-2 pointer-events-auto">
          <PresetRecipesMenu
            isOpen={showAddMenu}
            menuRef={addMenuRef}
            onSelectPreset={(goal) => {
              onSend(goal);
              setShowAddMenu(false);
              onCloseTextInput();
            }}
          />
        </div>
      )}

      {/* Smooth collapsible bottom-right text input popup */}
      <div
        className={`pointer-events-auto origin-bottom-right transition-all duration-300 ease-out ${
          isOpen
            ? 'w-[340px] sm:w-[420px] rounded-full bg-slate-900/95 border border-slate-700/80 focus-within:border-cyan-400 focus-within:ring-2 focus-within:ring-cyan-500/20 backdrop-blur-2xl shadow-2xl shadow-black/80 px-3 py-2 flex items-center gap-2'
            : 'w-12 h-12 rounded-full'
        }`}
      >
        {!isOpen ? (
          <button
            type="button"
            data-testid="keyboard-fallback-toggle"
            onClick={onOpenTextInput}
            aria-label="Open text input"
            title="Type command (press /)"
            className="w-12 h-12 rounded-full bg-slate-900/90 hover:bg-slate-800 text-cyan-300 hover:text-cyan-200 border border-cyan-500/40 hover:border-cyan-400/70 backdrop-blur-2xl shadow-xl shadow-black/60 hover:shadow-[0_0_18px_rgba(0,240,255,0.28)] flex items-center justify-center transition-all duration-200 hover:scale-105 active:scale-95 focus:outline-none cursor-pointer"
          >
            <Keyboard className="w-5 h-5" />
          </button>
        ) : (
          <>
            {/* Quick Presets (+) Button */}
            <button
              ref={plusButtonRef}
              type="button"
              onClick={() => setShowAddMenu((prev) => !prev)}
              className="p-1.5 rounded-full hover:bg-slate-800 text-slate-400 hover:text-cyan-300 transition-all shrink-0 focus:outline-none cursor-pointer"
              title={showAddMenu ? 'Close Presets' : 'Preset Recipes'}
            >
              <Plus
                className={`w-4 h-4 transition-transform duration-200 ${
                  showAddMenu ? 'rotate-45 text-cyan-400' : ''
                }`}
              />
            </button>

            {/* Seamless Text Input (Voice-Only Output) */}
            <input
              ref={textInputRef}
              data-seyal-input="true"
              type="text"
              value={inputMessage}
              onChange={(e) => setInputMessage(e.target.value)}
              onKeyDown={onKeyDown}
              placeholder="Type command (voice reply only)..."
              className="flex-1 min-w-0 bg-transparent text-slate-100 placeholder-slate-500 text-sm px-1.5 py-1 border-0 outline-none focus:outline-none ring-0 focus:ring-0 shadow-none"
              style={{ border: 'none', outline: 'none', boxShadow: 'none' }}
            />

            {/* Send Button (↑) */}
            <button
              type="button"
              data-testid="send-text-input-btn"
              onClick={() => onSend()}
              disabled={!inputMessage.trim()}
              className="w-8 h-8 rounded-full bg-cyan-500/20 hover:bg-cyan-500/35 disabled:opacity-25 text-cyan-300 hover:text-white border border-cyan-500/40 flex items-center justify-center transition-all shrink-0 focus:outline-none cursor-pointer"
              title="Send command (voice reply only)"
              aria-label="Send command"
            >
              <ArrowUp className="w-4 h-4 stroke-[2.5]" />
            </button>

            {/* Close Popup Button (X) */}
            <button
              type="button"
              data-testid="close-text-input-btn"
              onClick={onCloseTextInput}
              aria-label="Close text input"
              title="Close (Esc)"
              className="w-8 h-8 rounded-full bg-slate-800/80 hover:bg-slate-700 text-slate-400 hover:text-slate-100 border border-slate-700/70 flex items-center justify-center transition-all shrink-0 focus:outline-none cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </>
        )}
      </div>
    </div>
  );
};
