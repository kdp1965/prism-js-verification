#!/usr/bin/env python3
"""The USB full-speed device chroma (chroma_usb_fs.v) as a state diagram.

Describes the machine with fsm_diagram (boxes on a grid, edges between box
borders, every position relative to a box) and writes usb_fs_fsm.txt, the
AscEE source of usb_fs_fsm.png:

    python3 usb_fs_fsm_gen.py && ascee -t light usb_fs_fsm.txt

Rows follow the packet: A the token from the host, B its first byte, C its
second byte and the IN decision, D the DATA packet of a SETUP / OUT and the
start of our response, E the response itself.  A box's lines are the state
name, its state numbers (the pairs n, m are the BITS / BYTE halves of one
byte shift) and, when it has one, its else branch.
"""

from fsm_diagram import Diagram

d = Diagram("USB FS chroma: states and transitions")

# ---- row A: the packet from the host
d.box("IDLE",    0, 0, ["IDLE", "0", "flags 00"])
d.box("SYNC",    1, 0, ["SYNC", "1, 2"])
d.box("PID",     2, 0, ["PID", "3", "else: IGNORE"])
d.box("PID2",    3, 0, ["PID2", "4"])
d.box("TOK_PID", 4, 0, ["TOK_PID", "5", "flags IN,SOF"])
d.arrow("IDLE", "SYNC", "busy")
d.arrow("SYNC", "PID", "byte")
d.arrow("PID", "PID2", "not data")
d.arrow("PID2", "TOK_PID", "token")
# PID2 -> SYNC: the byte was the sync, over the top of the row
d.edge(["PID2.top", "y:PID2.top-2", "x:SYNC.cx", "SYNC.top"],
       label=("sync", "x:PID.cx-2", "y:PID.top-1"))

# ---- row B: token byte 1
d.box("TOK1",      1, 1, ["TOK1", "12, 13", "SOF: IGNORE"])
d.box("TOK1_CHK",  2, 1, ["TOK1_CHK", "14", "else: IGNORE"])
d.box("TOK1I",     3, 1, ["TOK1I", "15, 16"])
d.box("TOK1I_CHK", 4, 1, ["TOK1I_CHK", "17", "else: IGNORE"])
d.arrow("TOK1", "TOK1_CHK", "byte")
d.arrow("TOK1I", "TOK1I_CHK", "byte")
# TOK_PID -> TOK1I (IN): out of the right side, round and down
d.edge(["TOK_PID.right", "x:TOK_PID.right+3", "y:TOK1I.top-3", "x:TOK1I.cx", "TOK1I.top"],
       label=("IN", "x:TOK_PID.right+5", "y:TOK_PID.cy+2"))
# TOK_PID -> TOK1 (OUT / SETUP / SOF): straight down and left, under the IN line
d.edge(["TOK_PID.bottom", "y:TOK1.top-2", "x:TOK1.cx", "TOK1.top"],
       label=("OUT, SETUP, SOF", "x:PID.left+2", "y:TOK1.top-3"))

# ---- row C: token byte 2 and the IN decision
d.box("TOK2",     2, 2, ["TOK2", "6, 7"])
d.box("TOK2_DEC", 3, 2, ["TOK2_DEC", "8"])
d.box("IN_DEC",   4, 2, ["IN_DEC", "9"], attr="{hl}")
d.box("NAK",      5, 2, ["NAK", "10", "flags 00"])
d.arrow("TOK2", "TOK2_DEC", "byte")
d.arrow("TOK2_DEC", "IN_DEC", "IN")
d.arrow("IN_DEC", "NAK")
# TOK1_CHK -> TOK2 (ours: push the token), TOK1I_CHK -> TOK2 (ours: F0 <= endp[0])
d.edge(["TOK1_CHK.bottom", "TOK2.top"],
       label=("ours: push the token", "x:TOK2.cx+6", "y:TOK2.top-2"))
d.edge(["TOK1I_CHK.bottom", "y:TOK1I_CHK.bottom+2", "x:TOK2.cx+4", "TOK2.top+4"],
       label=("ours: F0 <= endp[0]", "x:TOK2_DEC.left+1", "y:TOK1I_CHK.bottom+1"))

# ---- row D: the DATA packet of our SETUP / OUT, and the response start
d.box("DSYNC",    0, 3, ["DSYNC", "25, 26"])
d.box("DPID",     1, 3, ["DPID", "27", "else: IGNORE"])
d.box("DATA",     2, 3, ["DATA", "29, 30", "push, CRC"])
d.box("DATA_END", 3, 3, ["DATA_END", "31", "bad CRC:IDLE"])
d.box("WAIT_EOP", 4, 3, ["WAIT_EOP", "18", "SE0 then J"])
d.box("SEND",     5, 3, ["SEND", "11", "flags 10"])
d.arrow("DSYNC", "DPID", "byte")
d.arrow("DPID", "DATA", "DATA0/1")
d.arrow("DATA", "DATA_END", "!busy")
d.arrow("DATA_END", "WAIT_EOP", "CRC ok")
d.arrow("SEND", "WAIT_EOP")
# TOK2_DEC -> DSYNC: SETUP / OUT, push the token, the DATA packet follows
d.edge(["TOK2_DEC.bottom-3", "y:TOK2_DEC.bottom+2", "x:DSYNC.cx", "DSYNC.top"],
       label=("SETUP / OUT: push the token", "x:DPID.left+2", "y:TOK2_DEC.bottom+1"))
# IN_DEC -> SEND (ready, queued, tagged) and NAK -> WAIT_EOP, crossing
d.edge(["IN_DEC.bottom-3", "y:IN_DEC.bottom+3", "x:SEND.cx", "SEND.top"],
       label=("ready, queued, tag==f0", "x:IN_DEC.cx-1", "y:IN_DEC.bottom+1"))
d.edge(["NAK.bottom-3", "y:NAK.bottom+2", "x:WAIT_EOP.cx+4", "WAIT_EOP.top+4"])
# DPID -> DSYNC (it was the sync), DATA -> DATA (a byte: push it, CRC)
d.edge(["DPID.bottom-3", "y:DPID.bottom+2", "x:DSYNC.cx+4", "DSYNC.bottom+4"],
       label=("sync", "x:DSYNC.cx+7", "y:DSYNC.bottom+1"))
d.edge(["DATA.bottom-4", "y:DATA.bottom+2", "x:DATA.cx+4", "DATA.bottom+4"],
       label=("byte", "x:DATA.cx-2", "y:DATA.bottom+1"))
# WAIT_EOP -> TX_DELAY: J after SE0, load the turnaround timer
d.edge(["WAIT_EOP.bottom", "y:TX_DELAY.top-2", "x:TX_DELAY.cx", "TX_DELAY.top"],
       label=("J after SE0: load the turnaround timer", "x:TX_SYNC.left+2", "y:TX_DELAY.top-1"))

# ---- row E: our response
d.box("TX_DELAY", 1, 4, ["TX_DELAY", "19"])
d.box("TX_SYNC",  2, 4, ["TX_SYNC/", "BYTE", "20, 21"])
d.box("TX_NEXT2", 3, 4, ["TX_NEXT2", "22", "ACK if F0"])
d.box("TX_LAST",  4, 4, ["TX_LAST/2", "23, 24"])
d.box("IGNORE",   5, 4, ["IGNORE", "28"])
d.arrow("TX_DELAY", "TX_SYNC", "timer 0")
d.arrow("TX_SYNC", "TX_NEXT2", "byte, end")
d.arrow("TX_NEXT2", "TX_LAST", "handshake")
d.arrow("TX_LAST", "IGNORE", "byte: EOP")
# TX self loop (the next data byte), TX_NEXT2 -> IGNORE (data done: EOP)
d.edge(["TX_SYNC.bottom-4", "y:TX_SYNC.bottom+2", "x:TX_SYNC.cx+4", "TX_SYNC.bottom+4"],
       label=("byte, F1, FIFO B not empty: pop the next", "x:TX_DELAY.left+12", "y:TX_SYNC.bottom+3"))
d.edge(["TX_NEXT2.bottom", "y:TX_NEXT2.bottom+2", "x:IGNORE.cx", "IGNORE.bottom"],
       label=("F1: data sent, EOP", "x:TX_NEXT2.left+9", "y:TX_NEXT2.bottom+3"))
# IGNORE -> IDLE: up the right margin and over the top
d.edge(["IGNORE.right", "x:IGNORE.right+3", "y:IDLE.top-3", "x:IDLE.cx", "IDLE.top"],
       label=("line idle", "x:NAK.left", "y:IDLE.top-2"))

# ---- legend and AscEE attributes
d.note("USB full-speed device chroma (chroma_usb_fs.v): 32 states, the pairs n, m are the BITS / BYTE halves of one byte shift.")
d.note("SYNC, TOK1, TOK1I, TOK2, DSYNC return to IDLE when the line goes quiet (not drawn); the third line of a box is its else branch.")
d.note("IN_DEC (shaded) is the 2026-12-21 change: endpoint 2 or above, or the packet not ready, or nothing tagged for this endpoint, all give NAK.")
d.attr("{:FILE theme light scale 2.0 font-size 11}")
d.attr("{:BOX blend cC0C0FF cE0E0FF text cBLK border cBLK border-width 1 radius 8 font-size 12}")
d.attr("{:hl blend cFFC0C0 cFFE8E8 text cBLK border cBLK border-width 1}")
d.attr("{# vim: set nowrap :}")

d.write("usb_fs_fsm.txt")
print("ok")
