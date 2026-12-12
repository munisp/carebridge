fn main(){
 let sum:i64=std::env::args().skip(1).map(|x|x.parse::<i64>().unwrap()).sum();
 println!("{}",sum);
}
