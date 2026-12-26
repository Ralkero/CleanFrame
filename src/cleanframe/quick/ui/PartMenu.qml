import QtQuick
// What an export contains.
Choices {
    title: "Export range"
    CmdChoice { command: "part.start"; title: "Starts here" }
    CmdChoice { command: "part.stop"; title: "Ends here" }
    Gap {}
    CmdChoice { command: "part.area"; title: "From the selected area" }
    CmdChoice { command: "part.preview"; title: "From this preview" }
    CmdChoice { command: "part.loop"; title: "From the loop range" }
    CmdChoice { command: "part.markers"; title: "Between the markers here" }
    CmdChoice { command: "part.off"; title: "Entire video" }
    Gap {}
    CmdChoice { command: "part.watch"; title: "Play it" }
    CmdChoice { command: "part.make"; title: "Preview it" }
    CmdChoice { command: "line.part"; title: "Zoom to it" }
}
