"""Common first names, used to double-check an owner's name.

When a site says "Mike Smith, Owner" the tool only trusts "Mike" if it is
a known first name, so business words ("Acme Plumbing, Owner") are
never mistaken for a person. Clear self-introductions ("Hi, I'm Mike,
the owner") don't need the list.

The list leans on names common in Texas: English, Spanish, Vietnamese,
Chinese, Indian, Arabic, African and other names, plus everyday short
forms (Mike, Bob, Lupe...). Missing a name only means the greeting
stays "Hi there" - the safe way to fail.
"""

from __future__ import annotations

import unicodedata

_NAMES = """
aaron abby abdul abe abel abigail abraham ada adam adan addison adela adrian adriana adrienne agnes agustin
ahmad ahmed aidan aiden aileen aisha al alan alana albert alberto alejandra alejandro alex alexa alexander
alexandra alexis alfonso alfred alfredo ali alice alicia alison allan allen allison alma alonzo alvin alyssa
amanda amber amelia amir amit amos amy ana anderson andre andrea andres andrew andy angel angela angelica
angelina angie anh anil anita ann anna anne annette annie anthony antoine antonio april araceli archie ariana
ariel arjun arlene armando arnold arnulfo art arthur arturo asha ashley ashok audrey august austin ava avery
bailey bao barbara barry bart beatrice beatriz becky belinda ben benito benjamin bernard bernardo bernice
bert beth betsy betty beverly bianca bill billy binh blake blanca bo bob bobby bonnie brad bradley brady
brandi brandon brandy brenda brent brett brian briana brianna bridget brittany brooke bruce bryan bryce
bubba bud buddy butch byron caleb calvin cameron camila candace candice cara carl carla carlos carmen carol
caroline carolyn carrie carson carter casey cassandra catherine cathy cecilia cedric celia cesar chad
chandler charlene charles charlie charlotte chase chelsea cheryl chester chidi chris christian christina
christine christopher christy chuck cindy claire clara clarence claudia clay clayton cliff clifford clint
clinton clyde cody colby cole colin colleen connie connor corey cory courtney craig cristian cruz crystal
cuong curt curtis cynthia daisy dale dallas dalton damian damon dan dana dane daniel daniela danielle danny
darin dario darius darla darlene darnell darrell darren darryl daryl dave david dawn dean deanna debbie
deborah debra deepa deepak delia della dena denise dennis derek derrick desiree destiny devin devon dexter
diana diane dianne diego dillon dinesh dolores dominic dominique don donald donna dora doris dorothy doug
douglas drew duane duc dung dustin dusty dwayne dwight dylan earl ebony ed eddie edgar edith edna eduardo
edward edwin efrain eileen elaine eleanor elena eli elias elijah elisa elizabeth ella ellen elliot elmer
eloy elsa elvis emeka emily emma emmanuel enrique eric erica erik erin ernest ernesto esmeralda esperanza
esteban estela esther ethan eugene eva evan evelyn ezequiel faisal faith fatima felicia felipe felix
fernando fidel flor florence floyd forrest francis francisco frank frankie franklin fred freddie freddy
frederick gabe gabriel gabriela gail ganesh garrett gary gavin gene george gerald gerardo gilbert gilberto
gina glen glenda glenn gloria gordon grace grady graham grant graciela greg gregg gregory guadalupe
guillermo gustavo guy hai hailey haley hamza hank hannah hanh hao harold harish harry harvey hassan hayden
heather hector heidi helen henry herbert herman hieu hilda hoa hoang holly homer hong hope howard hoyt hugh
hugo hui hung hunter huong hussein huy ibrahim ignacio imran irene iris irma isaac isabel isabella isaiah
ismael israel ivan jack jackie jackson jacob jacqueline jade jaime jake jamal james jamie jan jane janet
janice jared jasmine jason javier jay jayden jean jeanette jeff jeffery jeffrey jenna jennifer jenny jeremiah
jeremy jerome jerry jesse jessica jesus jian jill jim jimmy jing jo joan joann joanne joaquin jodi jody joe
joel joey john johnny jon jonathan jordan jorge jose joseph josephine josh joshua josie joy joyce juan juana
judith judy julia julian julie julio jun justin kaitlyn kalpana kamal karen kari karim karina karl kate
katelyn katherine kathleen kathryn kathy katie kay kayla keith kelly kelsey ken kendall kendra kenneth kenny
kent kerry kevin khalid khanh khoa kim kimberly kiran kirk kristen kristin kristina kristy krishna kurt
kwame kyle lakshmi lam lamar lan lance larry latoya laura lauren laurie lawrence layla leah lee leo leon
leonard leonardo leroy leslie leticia levi lewis li liam lillian lily linda lindsay lindsey linh lisa lloyd
logan lois lonnie lora loren lorena lorenzo loretta lori lorraine louis louise lucas lucia lucy luis luke
lupe luz lydia lynn mackenzie madeline madison mahesh mai makayla malcolm mandy manny manoj manuel marc
marcela marcia marco marcos marcus margaret margarita maria mariah marian mariana marie marilyn mario marion
marisol marissa mark marlene marsha marshall martha martin marty marvin mary mason mateo matt matthew
maureen mauricio max maxine maya megan meghan mehmet melanie melinda melissa melvin meredith mia micah
michael michelle miguel mike mildred miles milton mindy minh ming miranda miriam misty mitch mitchell mo
mohamed mohammad mohammed monica monique monty morgan muhammad mustafa myra myron nabil nadia nam nancy
naomi natalie natasha nate nathan nathaniel naveen neal ned neha neil nelson ngoc nguyen nhan nicholas
nick nicole nikhil nina noah noel nolan noor nora norma norman octavio olga olivia omar orlando oscar
owen pablo paige pam pamela paola pat patricia patrick patsy paul paula pauline pedro peggy penny perry
pete peter phil philip phillip phong phuc phuong phyllis pooja pradeep priscilla priya quang quentin
quincy rachel rafael raj rajesh ralph ramesh ramiro ramon ramona randall randy raquel raul ravi ray raymond
reba rebecca reggie regina reginald renee rene reuben rex reyna reynaldo ricardo rich richard rick ricky
rigoberto riley rita rob robert roberta roberto robin rocky rod roderick rodney rodolfo rodrigo rogelio
roger roland rolando roman ron ronald ronnie rosa rosalinda rosario rose rosemary ross roxanne roy ruben
ruby rudy russ russell rusty ruth ryan sabrina sachin sadie sal salvador sam samantha sameer samir samuel
sandeep sandra sandy sanjay santiago santos sara sarah saul savannah scott sean selena sergio seth shane
shannon shanti sharon shaun shawn shawna sheila shelby shelly sherri sherry shirley sidney silvia simon
sofia son sonia sonny sophia stacey stacy stan stanley stella stephanie stephen steve steven stuart sue
sunil sunita suresh susan suzanne sydney sylvia tam tamara tami tammy tanya tara tariq taylor ted teresa
teri terrance terrence terri terry thanh thao theodore theresa thomas thu tien tiffany tim timothy tina
toby todd tom tomas tommy toni tony tonya tracey tracy travis trent trevor tricia trina trinidad trisha
troy trung tuan tunde tyler tyrone ulises uyen valentin valerie van vanessa vaughn vernon veronica vicki
vicky victor victoria vijay vikram vince vincent vinh vinod viola violet virgil virginia vivian vu vy wade
walker wallace walt walter wanda warren wayne wei wendell wendy wes wesley whitney will willard william
willie wilson xavier xin yasmin yesenia yolanda yousef yusuf yvette yvonne zach zachary zainab zane zoe
"""

FIRST_NAMES = frozenset(_NAMES.split())


def plain(name: str) -> str:
    """Lower-case without accents: 'José' -> 'jose'."""
    decomposed = unicodedata.normalize("NFKD", name)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def is_known_first_name(name: str) -> bool:
    return plain(name) in FIRST_NAMES
