# How fast, how heavy

Starts the real app several times, with Entis and with `SNIPUX_UI=qt`, each in
a throwaway home folder, and writes the times, the memory and pictures of the
screen.

```sh
python -m tools.speed.compare --out somewhere-new --runs 3
```

It puts windows on the screen you are on. On Linux give it one of its own.
Windows needs `psutil`. `.github/workflows/windows-trial.yml` runs it on a
Windows machine, by hand only.

| Number | What it is |
| --- | --- |
| `shown` | From the shortcut until the overlay is asked to show |
| `frozen` | Until the frozen screen has been painted |
| `bar` | Until the capture bar has a picture with Entis on it |
| `live` | Until that picture comes from the page, and not from last time |
| `drawn` | Until a window has everything in it |
| `stall` | The longest the app did not answer meanwhile |
| `mb` | Memory of the app and all its processes: PSS on Linux, private on Windows |

`tools.speed.real` is what the numbers above leave out: a recording of
2558x1438 opened from Recents and from the editor's list, one of four minutes,
a cut exported with and without ffmpeg, and Recents frame by frame. It needs
an ffmpeg to make the recordings with.

| Number | What it is |
| --- | --- |
| `picture` | From the click to the first frame of the recording |
| `answers_from` | When the last wait of 60 ms or more was over |
| `stall`, `stalled` | The longest the window did not answer, and all of it |
| `progress_seen`, `percents` | When the page first said how far an export is, and how many times it changed |
| `still`, `late` | When the last card stopped, and how many frames came late |

`problems.txt` has what a run printed, if it printed anything it should not.
`tools.speed.one` is a single run and takes the steps to do as `--do`.
