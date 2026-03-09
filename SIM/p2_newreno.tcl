# Problem 2 - NewReno scenario
# Generates:
#   - full trace: p2_newreno.tr
#   - cw/rto log: p2_newreno.cw

set tracefile "p2_newreno.tr"
set cwfile    "p2_newreno.cw"

set ns [new Simulator]

set nf  [open $tracefile w]
$ns trace-all $nf

set nff [open $cwfile w]

proc finish {} {
    global ns nf nff
    $ns flush-trace
    close $nf
    close $nff
    exit 0
}

proc record_newreno {} {
    global ns tcp1 nff

    set now    [$ns now]
    set cwnd   [$tcp1 set cwnd_]
    set tick   [$tcp1 set tcpTick_]
    set srtt_r [$tcp1 set srtt_]
    set rttv_r [$tcp1 set rttvar_]

    if {$srtt_r == 0} {
        set rto 3.0
    } else {
        set rto [expr {(($srtt_r + 4.0 * $rttv_r) / 8.0) * $tick}]
        if {$rto < 0.2} {
            set rto 0.2
        }
    }

    puts $nff "$now $cwnd $rto"
    $ns at [expr {$now + 0.01}] "record_newreno"
}

# Nodes
set n0 [$ns node]
set n1 [$ns node]
set n2 [$ns node]
set n3 [$ns node]

# Links
$ns duplex-link $n0 $n2 250Kb 20ms DropTail
$ns duplex-link $n1 $n2 250Kb 20ms DropTail
$ns duplex-link $n2 $n3 50Kb 500ms DropTail

# Bottleneck queue
$ns queue-limit $n2 $n3 20

# UDP: n0 -> n3
set udp0 [new Agent/UDP]
$udp0 set class_ 0
$ns attach-agent $n0 $udp0

set null0 [new Agent/Null]
$ns attach-agent $n3 $null0
$ns connect $udp0 $null0

set exp0 [new Application/Traffic/Exponential]
$exp0 set rate_ 50Kb
$exp0 set packetSize_ 1000
$exp0 set burst_time_ 500ms
$exp0 set idle_time_ 500ms
$exp0 attach-agent $udp0

$ns at 20.0 "$exp0 start"
$ns at 180.0 "$exp0 stop"

# TCP NewReno: n1 -> n3
# In most ns-2 builds this class is Agent/TCP/Newreno.
# If your build rejects it, replace it with Agent/TCP/NewReno.
set tcp1 [new Agent/TCP/Newreno]
$tcp1 set class_ 1
$tcp1 set packetSize_ 1000
$tcp1 set tcpTick_ 0.01
$tcp1 set window_ 10

$ns attach-agent $n1 $tcp1

set sink1 [new Agent/TCPSink]
$ns attach-agent $n3 $sink1
$ns connect $tcp1 $sink1

set cbr1 [new Application/Traffic/CBR]
$cbr1 set rate_ 50Kb
$cbr1 set packetSize_ 1000
$cbr1 attach-agent $tcp1

$ns at 0.0 "$cbr1 start"
$ns at 0.0 "record_newreno"

$ns at 200.0 "$cbr1 stop"
$ns at 200.0 "finish"

$ns run