# Problem 2 - First scenario
# TCP RFC793edu + slow start + Jacobson/Karels
# Generates:
#   - full trace: p2_rfc793.tr
#   - cw/rto log: p2_rfc793.cw

set tracefile "p2_rfc793.tr"
set cwfile    "p2_rfc793.cw"

# Simulator
set ns [new Simulator]

# Trace files
set nf  [open $tracefile w]
$ns trace-all $nf

set nff [open $cwfile w]

# Finish procedure
proc finish {} {
    global ns nf nff
    $ns flush-trace
    close $nf
    close $nff
    exit 0
}

# Periodic logging of TCP state
proc record {} {
    global ns tcp1 nff

    set now    [$ns now]
    set cwnd   [$tcp1 set cwnd_]
    set rto    [expr [$tcp1 set rto_] * [$tcp1 set tcpTick_]]
    set srtt   [expr ([$tcp1 set srtt_] >> [$tcp1 set T_SRTT_BITS]) * [$tcp1 set tcpTick_]]
    set rttvar [expr ([$tcp1 set rttvar_] >> [$tcp1 set T_RTTVAR_BITS]) * [$tcp1 set tcpTick_]]

    puts $nff "$now $cwnd $rto $srtt $rttvar"

    $ns at [expr $now + 0.01] "record"
}

# Nodes
set n0 [$ns node]
set n1 [$ns node]
set n2 [$ns node]
set n3 [$ns node]

# Links (Problem 2)
$ns duplex-link $n0 $n2 250Kb 20ms DropTail
$ns duplex-link $n1 $n2 250Kb 20ms DropTail
$ns duplex-link $n2 $n3 50Kb  500ms DropTail

# Bottleneck queue at n2 -> n3
$ns queue-limit $n2 $n3 20

# ---------------------------
# UDP flow: n0 -> n3
# Exponential traffic at 50 Kbps
# active from t=20 to t=180
# ---------------------------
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

# ---------------------------
# TCP flow: n1 -> n3
# RFC793edu with:
#   - Karn RTT
#   - Jacobson/Karels RTT estimator
#   - exponential backoff
#   - slow start
# CBR source at 50 Kbps
# ---------------------------
set tcp1 [new Agent/TCP/RFC793edu]
$tcp1 set class_ 1

# MSS = 1000 bytes
$tcp1 set packetSize_ 1000

# Time resolution
$tcp1 set tcpTick_ 0.01

# CWMAX = 10 MSS
$tcp1 set window_ 10

# Required algorithms
$tcp1 set add793karnrtt_ true
$tcp1 set add793jacobsonrtt_ true
$tcp1 set add793expbackoff_ true
$tcp1 set add793slowstart_ true

$ns attach-agent $n1 $tcp1

set sink1 [new Agent/TCPSink]
$ns attach-agent $n3 $sink1
$ns connect $tcp1 $sink1

set cbr1 [new Application/Traffic/CBR]
$cbr1 set rate_ 50Kb
$cbr1 set packetSize_ 1000
$cbr1 attach-agent $tcp1

$ns at 0.0 "$cbr1 start"
$ns at 0.0 "record"

# Stop simulation
$ns at 200.0 "$cbr1 stop"
$ns at 200.0 "finish"

$ns run