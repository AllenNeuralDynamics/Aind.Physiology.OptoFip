/////////Serial_Lchika_Teensy_FIP//////////
// To trigger camera and LEDs/Lasers sequencially
//
// Kenta Hagihara@AIND started 2022 May 
// 220731 modified for Thor FIP implementation
// 221217 modified for OptoStim (also bug-fix in mode "d")
// 230307 modified for OptoStim2 (param flexibility + log in serial)
// 230424 modified for "1cam", image-splitter+Orca-based OphysSensorScreeningRig
// 251015 refactoring, mode n bug-fix
// 261207 FW_VERSION reported on every command; trial number settable from serial
// 261210 v1.3.0: "Protocol completed" printed when a finite mode finishes on its own
//        ("<key><pulsewidth>,<trials>", e.g. "p15000,40", "n0,20"); mode "z" calib-light loop fix
// 261208 FW 1.2.0: pulse-train duration settable from serial ("<key><pw>,<trials>,<seconds>")
//
// Serial protocol (from the OptoFip GUI or the serial monitor)
//   <key>                     e.g. "p"          defaults from this sketch
//   <key><pulsewidth>         e.g. "p15000"     pulse width in us (0 = default)
//   <key><pulsewidth>,<N>     e.g. "p0,20"      also overrides OptoTrialN (N > 0)
//   <key><pw>,<N>,<sec>       e.g. "p0,0,2.0"   also overrides OptoDuration (0 < sec < TrialLength);
//                                               OptoInterval = TrialLength - OptoDuration, so a trial
//                                               stays TrialLength long. Ignored by "u" and "w",
//                                               which sweep their own durations. 0 = default.
//   s                                           stop (read between trials)
//
// Operation Modes
// t:test-mode for coupling checking, no camera triggering
// c:continuas alt-trigger mode, stops with "s", starts with 10 "noLED" frames
// d:all LEDs continuously on, stops with "s", for FiberBleaching
// o:OptoStim1, 10Hz, stops with "s" (but need to wait for 1 trial ~20s)
// p:OptoStim2, 20Hz, stops with "s" (but need to wait for 1 trial ~20s)
// q:OptoStim3,  5Hz, stops with "s" (but need to wait for 1 trial ~20s)
// m:OptoStimMod, 20Hz, for now fixed 25 trials
// n:cycle through (1Hz 5HZ 10Hz, 20Hz, 40Hz) with option to x(5ms 10ms 15ms)
// r:OptoStim4, 1Hz, stops with "s" (but need to wait for 1 trial ~20s)
// v:OptoStim5, 40Hz, pulsewidth will be 1ms fixed. uneven ISI(13ms/32ms) stops with "s" (but need to wait for 1 trial ~20s)
// u:cycle through stim duartions 0.05s, 0.10s, 0.25s, 0.50s, 1.00s, 2.00s (20Hz)
// w:cycle through stim duartions 0.05s, 0.10s, 0.25s, 0.50s, 1.00s, 2.00s (40Hz), pulsewidth will be 1ms fixed
// z:system sensitivity calibration 10s baseline / 10s with calibrated light

///////////////////////////////////////

// Bump on every change that affects stimulation or timing; it is written into the
// acquisition metadata, so it must match the .hex flashed on the Teensy.
const char FW_VERSION[] = "1.3.0";

///////////////////////////////////////

void setup() {
  Serial.begin(9600); // opens serial port, sets data rate to 9600 bps

  pinMode(12, OUTPUT); //LED1 TTL (470nm, or functional channel)
  pinMode(11, OUTPUT); //LED2 TTL (415nm, Iso)
  pinMode(10, OUTPUT); //LED3 TTL (565nm, or Stim channel)
  pinMode(9, OUTPUT); //camera TTL (All Channels) 
  //pinMode(8, OUTPUT); //camera TTL (Red)
  //pinMode(7, OUTPUT); //OptoStim 
  pinMode(7, OUTPUT); //Calibration LED
  
  analogWriteResolution(12);   
}

void loop() {
  
  char key; 
  char key2;
  int var;
  int var1;
  int var2;
  int var3;
  int del1;
  int del2;
  int del3;
  int del4;
  int Amp1;
  int Amp2;
  int Amp3;
  
  int AmpOpt1;
  int AmpOpt2;
  int AmpOpt3;
  int AmpOpt4;
  int AmpOpt5;
  int OptoTrialN;
  int PulseW;
  float OptoDuration;
  int OptoBase;
  float OptoInterval;
  float TrialLength;
  
  int repN;

  ////Analog Amplitude////
  Amp1 = 4095;  //0-4095 (12bit) for photometry excitation
  Amp2 = 4095;
  Amp3 = 4095; //serving as a optostim amp; used in "d" too.
  //Amp1 = 0;  //0-4095 (12bit) for photometry excitation
  //Amp2 = 0;
  //Amp3 = 3000; //serving as a optostim amp; used in "d" too.
  
  AmpOpt1 =  500; // for mode "m"
  AmpOpt2 = 1000;
  AmpOpt3 = 2000;
  AmpOpt4 = 3000;
  AmpOpt5 = 4095; // Maximum
  ////// 60Hz ///////
  // del1 + del2 + del3 + del4 = 16666
  del1 = 15150; //in microsec, signal
  del2 = 1166; //in microsec, off
  del3 = 300; //in microsec, safety margin between LED-on and Camera-on
  del4 = 50; //in microsec, safety margin between LED-off and Camera-off

  repN=10; // Trial number for mode "a"


  ///OptoStim Params (10Hz)
  OptoTrialN =40; //Trial number
  //OptoTrialN = 10; 
  //OptoTrialN = 20;
  //OptoTrialN = 5;   
  PulseW = 5000; //in microsec, default: 10 msec = 10000
  //PulseW = 15000; //in microsec, default: 10 msec = 10000
  OptoDuration =0.50;// in sec, duration of a pulse-train
  //OptoDuration =2.0;// in sec, duration of a pulse-train
  OptoBase = 120; //in sec, length of baseline before stimulation
  //OptoBase = 10;
  TrialLength = 30;
  //TrialLength = 10; // in sec, total length of 1 trial
  
  OptoInterval = TrialLength - OptoDuration;
  
 //////////MAIN LOOP//////////////////////////////////////////////////////////////////////// 

  if ( Serial.available() ) {       
    char key = Serial.read();
    Serial.write( key );
    int value = Serial.parseInt(); // read the integer value (if provided)            
    int trialN = 0;                // optional ",<trials>" after the pulse width
    if (Serial.peek() == ',') {
      Serial.read();
      trialN = Serial.parseInt();
    }
    if (trialN > 0) {
      OptoTrialN = trialN;
    }
    float durationS = 0;           // optional ",<seconds>" after the trial number
    if (Serial.peek() == ',') {
      Serial.read();
      durationS = Serial.parseFloat();
    }
    bool durationSet = durationS > 0 && durationS < TrialLength && key != 'u' && key != 'w';
    if (durationSet) {
      OptoDuration = durationS;
      OptoInterval = TrialLength - OptoDuration;
    }
    if (isAlpha(key)) {
      Serial.println("");
      Serial.print("firmware_version: ");
      Serial.println(FW_VERSION);
      if (trialN > 0) {
        Serial.print("Received trial number ");
        Serial.println(trialN);
      }
      if (durationSet) {
        Serial.print("Received stim duration ");
        Serial.println(OptoDuration);
      } else if (durationS != 0) {
        Serial.print("Received stim duration ignored: ");
        Serial.println(durationS);
      }
    }

    // switch based on "key"
    switch( key ) {
 
      case 't': //test
      Serial.println("");
      Serial.println("Test No Camera Triggering_____________");           
      var = 0;
      
      while(var < repN){
        var2 = 0;

        while(var2 < 10){ //to make it 2Hz
          // Functional
          analogWrite(12,Amp1);
          //digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          analogWrite(12,0);
          //digitalWrite(9,LOW);
          delayMicroseconds(del2);
          
          // 415
          analogWrite(11,Amp2);
          //digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          analogWrite(11,0);
          //digitalWrite(9,LOW);
          delayMicroseconds(del2);

          delayMicroseconds(del1);
          delayMicroseconds(del2);
          var2++;
        }

          // Functional
          analogWrite(12,Amp1);
          //digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          analogWrite(12,0);
          //digitalWrite(9,LOW);
          delayMicroseconds(del2);
          
          // 415
          analogWrite(11,Amp2);
          //digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          analogWrite(11,0);
          //digitalWrite(9,LOW);
          delayMicroseconds(del2);

          // Stim
          analogWrite(10,Amp3);
          //digitalWrite(8,HIGH);
          delayMicroseconds(5000); //5ms on
          analogWrite(10,0);
          //digitalWrite(8,LOW);
          delayMicroseconds(del1-5000);
          delayMicroseconds(del2);

          var++;
          } //while
          
          break;
      
      ////////////////////////////////////////////
      case 'c':   // start:c, stop with "s"

      Serial.println("");
      Serial.println("ContunuosRecordings, Stops with 's'_____________");
      Serial.println("");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
           
      var = 0;
      while(var < 30){        //initial loop (no excitation; for camera floor noise ctrl)
          // Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //initial loop

      while(1>0){      
      var = 0;
      while(var < 10){        //small loop
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          //analogWrite(10,Amp3);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          //analogWrite(10,0);
          delayMicroseconds(del2);
          var++;
          } //small loop

      if ( Serial.available() ) {       
        key2 = Serial.read();            
        Serial.write( key2 );            
        switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }

      } //while large
          //hogehoge:
          //break;
      //default:
        //break;
     //switch c end

     ////////////////////////////////////////////
      case 'f':   // start:c, stop with "s"

      Serial.println("");
      Serial.println("ContunuosRecordings, Stops with 's'_____________");
      Serial.print("Functional Ch_Exc: ");
      Serial.println(Amp1);
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.println(Amp2);
      Serial.print("del1: ");
      Serial.println(del1);
      Serial.print("del2: ");
      Serial.println(del2);
      Serial.print("del3: ");
      Serial.println(del3);
      Serial.print("del4: ");
      Serial.println(del4);

      // 470 + Cam
      analogWrite(12,Amp1);
      analogWrite(11,Amp2);
      //analogWrite(10,Amp3);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);          
      delayMicroseconds(del4);
      analogWrite(12,0);
      analogWrite(11,0);
      //analogWrite(10,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(12,Amp1);
      analogWrite(11,Amp2);
      //analogWrite(10,Amp3);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(12,0);
      analogWrite(11,0);
      //analogWrite(10,0);
      delayMicroseconds(del2);
      // blank + Cam
      analogWrite(12,Amp1);
      analogWrite(11,Amp2);
      //analogWrite(10,Amp3);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      analogWrite(11,0);
      //analogWrite(10,0);
      delayMicroseconds(del2);
                     
      var = 0;
      while(var < 27){        //initial loop (no excitation; for camera floor noise ctrl)
          // Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //initial loop

      while(1>0){      
      var = 0;
      while(var < 10){        //small loop
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          //analogWrite(10,Amp3);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          //analogWrite(10,0);
          delayMicroseconds(del2);
          var++;
          } //small loop

      if ( Serial.available() ) {       
        key2 = Serial.read();            
        Serial.write( key2 );            
        switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }

      } //while large
          //hogehoge:
          //break;
      //default:
        //break;
     //switch f end

      ////////////////////////////////////////////
      case 'd':   // start:d, stop with "s"

      Serial.println("");
      Serial.println("Bleaching Mode, Stop with 's'_____________");     
      
      while(1>0){      
      var = 0;
      while(var < 10){        //small loop
          analogWrite(12,Amp1);
          analogWrite(11,Amp2);
          analogWrite(10,Amp3);
          delay(100);
          var++;
          } //small loop

      if ( Serial.available() ) {       
        key2 = Serial.read();            
        Serial.write( key2 );            
        switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }

      } //while large

      ////////////////////////////////////////////
      case 'o':

      if (value == 0) {
         Serial.println("");
         Serial.println("Received command o without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command o with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }
         
      Serial.println("");
      Serial.println("pulse_frequency: 10.0,");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: ");
      Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Functional + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      var = 0;
      while(var < OptoDuration*10){    //Stim Loop 10Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
          
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // blank + Cam
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 10Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // Functional + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;
    

      ////////////////////////////////////////////
      case 'p':

        if (value == 0) {
          Serial.println("");
          Serial.println("Received command p without pulsewidth value");
        } else {
          Serial.println("");
          Serial.print("Received command p with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
        }
      
      Serial.println("");
      Serial.println("pulse_frequency: 20.0,");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: ");
      Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      var = 0;
      while(var < OptoDuration*20){    //Stim Loop 20Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 20Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;


      ////////////////////////////////////////////
      case 'q':

      if (value == 0) {
          Serial.println("");
          Serial.println("Received command q without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command q with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }

      Serial.println("");
      Serial.println("pulse_frequency: 5.0,");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: ");
      Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      

      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      var = 0;
      while(var < OptoDuration*5){    //Stim Loop 5Hz

      // Stim
      // 470 + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);

      var3 = 0;
      while(var3 < 3){
      // 470 + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // blank + Cam
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var3++;
      }
      
      var++;
      } //Stim Loop 5Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;

 ////////////////////////////////////////////
      case 'm':

      if (trialN <= 0) {
        OptoTrialN = 25;  // default for mode "m"; override with "m<pw>,<N>"
      }

        if (value == 0) {
          Serial.println("");
          Serial.println("Received command m without pulsewidth value");
        } else {
          Serial.println("");
          Serial.print("Received command m with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
        }
      
      Serial.println("");
      Serial.println("OptoStim20Hz_____________");
      Serial.print("OptoTrialN: ");
      Serial.println(OptoTrialN);
      Serial.print("PulseW(um): ");
      Serial.println(PulseW);
      Serial.print("OptoDuration(s): ");
      Serial.println(OptoDuration);
      Serial.print("OptoInterval(s): ");
      Serial.println(OptoInterval);
      Serial.print("OptoBase(s): ");
      Serial.println(OptoBase);
      Serial.print("Functional Ch_Exc: ");
      Serial.println(Amp1);
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.println(Amp2);
      Serial.print("OptoStim: ");
      Serial.println(Amp3);      
      Serial.print("del1: ");
      Serial.println(del1);
      Serial.print("del2: ");
      Serial.println(del2);
      Serial.print("del3: ");
      Serial.println(del3);
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      switch (var1 % 5) {
        case 0:
        Amp3 = AmpOpt1; 
        break;
        case 1:
        Amp3 = AmpOpt2;
        break;
        case 2:
        Amp3 = AmpOpt3;
        break;
        case 3:
        Amp3 = AmpOpt4;
        break;
        case 4:
        Amp3 = AmpOpt5;
        break;
        default:
        Amp3 = 4095;
        break;
      }

      var = 0;
      while(var < OptoDuration*20){    //Stim Loop 20Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 20Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;


     ////////////////////////////////////////////
      case 'n':

      if (value == 0) {
          Serial.println("");
          Serial.println("Received command n without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command n with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }

      Serial.println("");
      Serial.println("pulse_frequency: [1.0, 5.0, 10.0, 20.0, 40.0],");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: ");
      Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      // ----- Initial baseline (uses OptoBase as-is) -----
      var = 0;
      while(var < OptoBase*20){        // baseline before trials
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      } // initial baseline
      
      var1 = 0;
      while(var1 < OptoTrialN){    // Stim+Baseline Loop Trials (1Hz -> 5Hz -> 10Hz -> 20Hz -> 40Hz)

      // ---------------- 1 Hz block ----------------
      {
        // targetCycles: desired # of 50ms cycles in the train (= round(OptoDuration * 20))
        int targetCycles = (int)(OptoDuration * 20.0f + 0.5f);
        // one 1Hz iteration consumes 20 cycles: [Stim] + 19 blank
        int iterSize = 20;
        int fullIters  = targetCycles / iterSize;
        int tailCycles = targetCycles - fullIters * iterSize;

        // Full iterations: keep original pattern (Stim once, then 19 blank cycles)
        var = 0;
        while(var < fullIters){
          // Stim (1 cycle)
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam (in blank slot)
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3); // OptoStim PulseW us
          analogWrite(10,0);      //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          // 19 blank cycles (Functional -> Iso -> Blank)
          var3 = 0;
          while(var3 < 19){
            // 470 + Cam
            analogWrite(12,Amp1);
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);
            delayMicroseconds(del4);
            analogWrite(12,0);
            delayMicroseconds(del2);
            // 415 + Cam
            analogWrite(11,Amp2);
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);    
            delayMicroseconds(del4);
            analogWrite(11,0);
            delayMicroseconds(del2);
            // blank + Cam
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);
            delayMicroseconds(del4);
            delayMicroseconds(del2);
            var3++;
          }
          var++;
        }

        // Tail: insert one Stim cycle at the head, then fill the rest with blank cycles
        if (tailCycles > 0) {
          // Stim 1 cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam (in blank slot)
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3);
          analogWrite(10,0);    //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          tailCycles--;
        }
        for (int t = 0; t < tailCycles; ++t) {
          // blank 1 cycle (Functional -> Iso -> Blank)
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
        }
      }

      // Post-stim baseline (keep OptoInterval exactly as original)
      var = 0;
      while(var < OptoInterval*20){        // post-stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      } // baseline


      // ---------------- 5 Hz block ----------------
      {
        int targetCycles = (int)(OptoDuration * 20.0f + 0.5f);
        // one 5Hz iteration consumes 4 cycles: [Stim] + 3 blank
        int iterSize = 4;
        int fullIters  = targetCycles / iterSize;
        int tailCycles = targetCycles - fullIters * iterSize;

        var = 0;
        while(var < fullIters){          // original "Stim + var3<3" kept
          // Stim (1 cycle)
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3); // OptoStim PulseW us
          analogWrite(10,0);      //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          // 3 blank cycles
          var3 = 0;
          while(var3 < 3){
            // 470 + Cam
            analogWrite(12,Amp1);
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);
            delayMicroseconds(del4);
            analogWrite(12,0);
            delayMicroseconds(del2);
            // 415 + Cam
            analogWrite(11,Amp2);
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);    
            delayMicroseconds(del4);
            analogWrite(11,0);
            delayMicroseconds(del2);
            // blank + Cam
            delayMicroseconds(del3);
            digitalWrite(9,HIGH);
            delayMicroseconds(del1);
            digitalWrite(9,LOW);
            delayMicroseconds(del4);
            delayMicroseconds(del2);
            var3++;
          }
          var++;
        }

        // Tail: 1st tail cycle has Stim, rest are blank cycles
        if (tailCycles > 0) {
          // Stim 1 cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3);
          analogWrite(10,0);    //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          tailCycles--;
        }
        for (int t = 0; t < tailCycles; ++t) {
          // blank 1 cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
        }
      }

      // Post-stim baseline (keep OptoInterval)
      var = 0;
      while(var < OptoInterval*20){
          // 3-frame blank as original
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      }


      // ---------------- 10 Hz block ----------------
      {
        int targetCycles = (int)(OptoDuration * 20.0f + 0.5f);
        // one 10Hz iteration consumes 2 cycles: [Stim] + 1 blank
        int iterSize = 2;
        int fullIters  = targetCycles / iterSize;
        int tailCycles = targetCycles - fullIters * iterSize;

        var = 0;
        while(var < fullIters){
          // Stim (1 cycle)
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3); // OptoStim PulseW us
          analogWrite(10,0);      //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          // 1 blank cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          var++;
        }

        // Tail: 1st tail cycle with Stim, then (tailCycles-1) blank cycles
        if (tailCycles > 0) {
          // Stim 1 cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3);
          analogWrite(10,0);    //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          tailCycles--;
        }
        for (int t = 0; t < tailCycles; ++t) {
          // blank 1 cycle
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
        }
      }

      // Post-stim baseline (keep OptoInterval)
      var = 0;
      while(var < OptoInterval*20){
          // 3-frame blank
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      }


      // ---------------- 20 Hz block ----------------
      {
        int targetCycles = (int)(OptoDuration * 20.0f + 0.5f);
        // one 20Hz iteration consumes 1 cycle: [Stim every cycle]
        int iterSize = 1;
        int fullIters  = targetCycles / iterSize;
        int tailCycles = targetCycles - fullIters * iterSize; // 0 or 1, but structure stays minimal

        var = 0;
        while(var < fullIters){
          // Stim every cycle (Functional -> Iso -> Blank with Stim)
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3); // OptoStim PulseW us
          analogWrite(10,0);      //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          var++;
        }

        // Tail head Stim (if any; typically 0 when rounded)
        if (tailCycles > 0) {
          // same as one cycle with Stim
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Stim + Cam
          analogWrite(10,Amp3); //StimOn
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(PulseW-del3);
          analogWrite(10,0);    //StimOff
          delayMicroseconds(del1-PulseW+del3);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          //tailCycles--;
        }
      }

      // Post-stim baseline (keep OptoInterval)
      var = 0;
      while(var < OptoInterval*20){
          // 3-frame blank
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      }


      // ---------------- 40 Hz block ----------------
      {
        int targetCycles = (int)(OptoDuration * 20.0f + 0.5f);
        // one 40Hz iteration consumes 1 cycle: [Stim x2 every cycle]
        int iterSize = 1;
        int fullIters  = targetCycles / iterSize;
        int tailCycles = targetCycles - fullIters * iterSize; // 0 or 1, but structure stays minimal

        var = 0;
        while(var < fullIters){
          // Functional
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // Iso
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Blank + Cam with double Stim (two pulses within exposure)
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          int gap = del1 - 2*PulseW; if (gap < 0) gap = 0;
          analogWrite(10,Amp3); delayMicroseconds(PulseW); analogWrite(10,0);
          delayMicroseconds(gap);
          analogWrite(10,Amp3); delayMicroseconds(PulseW); analogWrite(10,0);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);

          var++;
        }

        // Tail head Stim x2 (if any; typically 0 when rounded)
        if (tailCycles > 0) {
          // one cycle with double Stim
          // Functional
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // Iso
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // Blank + Cam with double Stim
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          int gap2 = del1 - 2*PulseW; if (gap2 < 0) gap2 = 0;
          analogWrite(10,Amp3); delayMicroseconds(PulseW); analogWrite(10,0);
          delayMicroseconds(gap2);
          analogWrite(10,Amp3); delayMicroseconds(PulseW); analogWrite(10,0);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          //tailCycles--;
        }
      }

      // Post-stim baseline (keep OptoInterval)
      var = 0;
      while(var < OptoInterval*20){
          // 3-frame blank
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
      }

      if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
      }
     
      var1++;
      }    // end of trial loop

      Serial.println("");

      Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)

      break;

    
////////////////////////////////////////////
      case 'r':

      if (value == 0) {
          Serial.println("");
          Serial.println("Received command r without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command r with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }

      Serial.println("");
      Serial.println("OptoStim:1Hz_____________");
      Serial.print("OptoTrialN: ");
      Serial.println(OptoTrialN);
      Serial.print("PulseW(um): ");
      Serial.println(PulseW);
      Serial.print("OptoDuration(s): ");
      Serial.println(OptoDuration);
      Serial.print("OptoInterval(s): ");
      Serial.println(OptoInterval);
      Serial.print("OptoBase(s): ");
      Serial.println(OptoBase);
      Serial.print("Functional Ch_Exc: ");
      Serial.println(Amp1);
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.println(Amp2);
      Serial.print("OptoStim: ");
      Serial.println(Amp3);      
      Serial.print("del1: ");
      Serial.println(del1);
      Serial.print("del2: ");
      Serial.println(del2);
      Serial.print("del3: ");
      Serial.println(del3);
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      

      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      var = 0;
      while(var < OptoDuration*1){    //Stim Loop 1Hz

      // Stim
      // 470 + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);

      var3 = 0;
      while(var3 < 19){
      // 470 + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // blank + Cam
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var3++;
      }
      
      var++;
      } //Stim Loop 1Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;

////////////////////////////////////////////
      case 'u':

      if (value == 0) {
          Serial.println("");
          Serial.println("Received command u without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command u with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }

      Serial.println("");
      Serial.println("pulse_frequency: 20.0,");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: [0.05, 0.10, 0.25, 0.50, 1.00, 2.00]");
      //Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials   ///loop through 0.05s, 0.10s, 0.25s, 0.50s, 1.00s, 2.00s 


      switch (var1 % 6) {
        case 0:
        OptoDuration = 0.05; 
        break;
        case 1:
        OptoDuration = 0.10; 
        break;
        case 2:
        OptoDuration = 0.25; 
        break;
        case 3:
        OptoDuration = 0.50; 
        break;
        case 4:
        OptoDuration = 1.00;
        break;
        case 5:
        OptoDuration = 2.00; 
        break;
      }
      
      var = 0;
      while(var < OptoDuration*20){    //Stim Loop 20Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(PulseW-del3); // OptoStim PulseW ms
      analogWrite(10,0);      //StimOff
      delayMicroseconds(del1-PulseW+del3);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 20Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;
    
////////////////////////////////////////////     


////////////////////////////////////////////
      case 'w':

      if (value == 0) {
          Serial.println("");
          Serial.println("Received command w with pulsewidth is 1ms");
          PulseW = 1000;
        } else {
          Serial.println("");
          Serial.print("Received command w with pulsewidth value ");
          Serial.println(value);
          Serial.println("");
          Serial.println("but the pulsewitdh is fixed at 1ms");
          PulseW = 1000;
        }

      Serial.println("");
      Serial.println("pulse_frequency: 40.0,");
      Serial.print("number_pulse_trains: ");
      Serial.print(OptoTrialN);
      Serial.println(",");
      Serial.print("pulse_width: ");
      Serial.print(PulseW);
      Serial.println(",");
      Serial.print("pulse_train_duration: [0.05, 0.10, 0.25, 0.50, 1.00, 2.00]");
      //Serial.print(OptoDuration);
      Serial.println(",");
      Serial.println("fixed_pulse_train_interval: true,");
      Serial.print("pulse_train_interval: ");
      Serial.print(OptoInterval);
      Serial.println(",");
      Serial.print("baseline_duration: ");
      Serial.print(OptoBase);
      Serial.println(",");
      Serial.print("Signal Ch_Exc: ");
      Serial.print(Amp1);
      Serial.println(",");
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.print(Amp2);
      Serial.println(",");
      Serial.print("OptoStim: ");
      Serial.print(Amp3);
      Serial.println(",");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials   ///loop through 0.05s, 0.10s, 0.25s, 0.50s, 1.00s, 2.00s 


      switch (var1 % 6) {
        case 0:
        OptoDuration = 0.05; 
        break;
        case 1:
        OptoDuration = 0.10; 
        break;
        case 2:
        OptoDuration = 0.25; 
        break;
        case 3:
        OptoDuration = 0.50; 
        break;
        case 4:
        OptoDuration = 1.00;
        break;
        case 5:
        OptoDuration = 2.00; 
        break;
      }
      
      var = 0;
      while(var < OptoDuration*20){    //Stim Loop 40Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(PulseW); // OptoStim PulseW=1000 fixed
      analogWrite(10,0);    //StimOff
      delayMicroseconds(del1-PulseW-PulseW);
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(PulseW);
      analogWrite(10,0);  //Stimoff
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 40Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;
    
////////////////////////////////////////////   

////////////////////////////////////////////
      case 'v':
      
      if (value == 0) {
          Serial.println("");
          Serial.println("Received command v without pulsewidth value");
         } 
      else {
          Serial.println("");
          Serial.print("Received command v with pulsewidth value ");
          Serial.println(value);
          PulseW = value;
         }

         
        //if (value == 0) {
          //Serial.println("");
          //Serial.println("Received command v pulsewidth is 1ms");
          //PulseW = 1000;
        //} else {
          //Serial.println("");
          //Serial.print("Received command v with pulsewidth value ");
          //Serial.println(value);
          //Serial.println("");
          //Serial.println("but the pulsewitdh is fixed at 1ms");
          //PulseW = 1000;
        //}
        
      
      Serial.println("");
      Serial.println("OptoStim40Hz_____________");
      Serial.print("OptoTrialN: ");
      Serial.println(OptoTrialN);
      Serial.print("PulseW(um): ");
      Serial.println(PulseW);
      Serial.print("OptoDuration(s): ");
      Serial.println(OptoDuration);
      Serial.print("OptoInterval(s): ");
      Serial.println(OptoInterval);
      Serial.print("OptoBase(s): ");
      Serial.println(OptoBase);
      Serial.print("Functional Ch_Exc: ");
      Serial.println(Amp1);
      Serial.print("Isosbestic Ch_Exc: ");
      Serial.println(Amp2);
      Serial.print("OptoStim: ");
      Serial.println(Amp3);      
      Serial.print("del1: ");
      Serial.println(del1);
      Serial.print("del2: ");
      Serial.println(del2);
      Serial.print("del3: ");
      Serial.println(del3);
      Serial.print("del4: ");
      Serial.println(del4);
      
 
      var = 0;
      while(var < OptoBase*20){        //baseline
          // Function + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline
      
      
      var1 = 0;
      while(var1 < OptoTrialN){    //Stim+Baseline Loop Trials

      var = 0;
      while(var < OptoDuration*20){    //Stim Loop 40Hz

      // Stim
      // Function + Cam
      analogWrite(12,Amp1);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      analogWrite(12,0);
      delayMicroseconds(del2);
      // 415 + Cam
      analogWrite(11,Amp2);
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      delayMicroseconds(del1);
      digitalWrite(9,LOW);    
      delayMicroseconds(del4);
      analogWrite(11,0);
      delayMicroseconds(del2);
      // Stim + Cam
      delayMicroseconds(del3);
      digitalWrite(9,HIGH);
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(PulseW); // OptoStim PulseW=1000 fixed
      analogWrite(10,0);    //StimOff
      delayMicroseconds(del1-PulseW-PulseW);
      analogWrite(10,Amp3); //StimOn
      delayMicroseconds(PulseW);
      analogWrite(10,0);  //Stimoff
      digitalWrite(9,LOW);
      delayMicroseconds(del4);
      delayMicroseconds(del2);
      var++;
      } //Stim Loop 40Hz

      var = 0;
      while(var < OptoInterval*20){        //post stim baseline
          // 470 + Cam
          analogWrite(12,Amp1);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          analogWrite(12,0);
          delayMicroseconds(del2);
          // 415 + Cam
          analogWrite(11,Amp2);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);    
          delayMicroseconds(del4);
          analogWrite(11,0);
          delayMicroseconds(del2);
          // blank + Cam
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //baseline

       if ( Serial.available() ) {       
          key2 = Serial.read();           
          Serial.write( key2 );            
          switch( key2 ) {
          case 's':
          goto hogehoge;
          }
          }
     
     var1++;
     }    //Stim+Baseline Loop Trials
     Serial.println("");
     Serial.println("Protocol completed");  // 261210: natural end of protocol (not sent on manual stop)
     break;


      ////////////////////////////////////////////
      case 'z':   // start:z, stop with "s"

      Serial.println("");
      Serial.println(", 'z' Calibration mode for 20s - 10s off/ 10s on");
      Serial.println("");
      Serial.print("exposure_time: ");
      Serial.print(del1);
      Serial.println(",");
      Serial.print("del2: ");
      Serial.print(del2);
      Serial.println(",");
      Serial.print("del3: ");
      Serial.print(del3);
      Serial.println(",");
      Serial.print("del4: ");
      Serial.println(del4);
           
      var = 0;
      while(var < 600){        //initial loop (no excitation, no Calib light; for camera floor noise ctrl)
          // without Calb Stim
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //initial loop

          
      digitalWrite(7,HIGH); //Calib light +
      
      var = 0;  // 261207 fix: without this reset the calib-light loop was skipped
      while(var < 600){        //initial loop (no excitation; Calib light +;)
          // without Calb Stim
          delayMicroseconds(del3);
          delayMicroseconds(del3);
          digitalWrite(9,HIGH);
          delayMicroseconds(del1);
          digitalWrite(9,LOW);          
          delayMicroseconds(del4);
          delayMicroseconds(del2);
          var++;
          } //initial loop

     digitalWrite(7,LOW); //Calib light +
     Serial.println("");
     Serial.println("Protocol completed");  // 261210

     ////////////////////////////////////////////
     
      case 's':
          hogehoge:    
          analogWrite(12,0);
          analogWrite(11,0);
          analogWrite(10,0);
          digitalWrite(9,LOW);
          //digitalWrite(8,LOW); not used
          
          Serial.println("");
          Serial.println("Experiment Manually Stopped_____________");
                 
          break;
          default:
        break;

    } // switch end
  } // if
}
