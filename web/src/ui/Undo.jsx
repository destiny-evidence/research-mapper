/**
 * Undo the last change to an editor, or put it back as the step suggested it.
 * `busy` holds both while a change is still landing.
 */
export function Undo({ edits, busy = false }) {
  return (
    <>
      <button
        type="button"
        class="btn plain undo"
        disabled={!edits.canUndo || busy}
        title={edits.undoLabel ? `Undo ${edits.undoLabel}` : "Nothing to undo"}
        onClick={edits.undo}
      >
        {edits.undoLabel ? `Undo ${edits.undoLabel}` : "Undo"}
      </button>
      <button
        type="button"
        class="btn plain"
        disabled={!edits.changed || busy}
        title="Put the list back as it was suggested"
        onClick={edits.reset}
      >
        Reset to suggested
      </button>
    </>
  );
}
